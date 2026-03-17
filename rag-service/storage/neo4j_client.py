"""
T15.3 · Neo4j 驱动封装

单例驱动，服务启动时初始化，对外提供：
- health_check()       连通性验证（写入 main.py lifespan）
- run_query()          通用 Cypher 查询执行（同步）
- run_write()          写操作专用（明确语义）
- close()              关闭驱动（lifespan 退出时调用）

设计原则：
- 驱动（Driver）全局单例；Session 按需创建/关闭，不跨请求复用
- 所有查询通过 run_query / run_write 执行，调用方只传 Cypher + params
- 不在此层处理业务逻辑，保持纯 IO 封装
"""

from typing import Any

from neo4j import GraphDatabase, Driver
from neo4j.exceptions import ServiceUnavailable, AuthError
from loguru import logger

from config import settings


# ── 单例驱动 ──────────────────────────────────────────────────────────────────

_driver: Driver | None = None


def get_driver() -> Driver:
    """获取全局单例驱动，首次调用时初始化。"""
    global _driver
    if _driver is None:
        _driver = GraphDatabase.driver(
            settings.neo4j_uri,
            auth=(settings.neo4j_user, settings.neo4j_password),
            max_connection_lifetime=3600,       # 连接最大生命周期（秒）
            max_connection_pool_size=50,
            connection_acquisition_timeout=30,  # 等待连接超时（秒）
        )
    return _driver


def close() -> None:
    """关闭驱动，释放连接池（在 lifespan 退出时调用）。"""
    global _driver
    if _driver is not None:
        _driver.close()
        _driver = None
        logger.info("[Neo4j] 驱动已关闭")


# ── T0.4 连通性验证 ───────────────────────────────────────────────────────────

def health_check() -> dict[str, Any]:
    """
    验证 Neo4j 连通性。
    执行最轻量的 RETURN 1 查询，确认 Bolt 通道可用。
    """
    try:
        driver = get_driver()
        with driver.session(database=settings.neo4j_database) as session:
            result = session.run("RETURN 1 AS ping")
            record = result.single()
            if record and record["ping"] == 1:
                return {"status": "ok", "uri": settings.neo4j_uri}
        return {"status": "error", "detail": "查询返回空结果"}
    except AuthError as e:
        return {"status": "error", "detail": f"认证失败: {e}"}
    except ServiceUnavailable as e:
        return {"status": "error", "detail": f"服务不可达: {e}"}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


# ── 通用查询接口 ──────────────────────────────────────────────────────────────

def run_query(
    cypher: str,
    params: dict[str, Any] | None = None,
    *,
    database: str | None = None,
) -> list[dict[str, Any]]:
    """
    执行只读 Cypher 查询，返回结果列表。

    Args:
        cypher:   Cypher 查询语句
        params:   查询参数字典（防注入）
        database: 目标数据库名称（None 时使用 settings.neo4j_database）

    Returns:
        每条记录转换为 dict 的列表
    """
    driver = get_driver()
    db = database or settings.neo4j_database
    with driver.session(database=db) as session:
        result = session.run(cypher, params or {})
        return [record.data() for record in result]


def run_write(
    cypher: str,
    params: dict[str, Any] | None = None,
    *,
    database: str | None = None,
) -> list[dict[str, Any]]:
    """
    在显式写事务中执行 Cypher，返回结果列表。
    适用于 CREATE / MERGE / SET / DELETE 等写操作。

    Args:
        cypher:   Cypher 写操作语句
        params:   查询参数字典
        database: 目标数据库名称（None 时使用 settings.neo4j_database）

    Returns:
        每条记录转换为 dict 的列表（多数写操作为空列表）
    """
    driver = get_driver()
    db = database or settings.neo4j_database

    def _tx(tx):
        result = tx.run(cypher, params or {})
        return [record.data() for record in result]

    with driver.session(database=db) as session:
        return session.execute_write(_tx)


def run_write_batch(
    cypher: str,
    params_list: list[dict[str, Any]],
    *,
    database: str | None = None,
) -> None:
    """
    在单个写事务中批量执行同一 Cypher（不同 params），减少事务开销。
    适用于批量 MERGE 实体 / 关系场景。

    Args:
        cypher:      Cypher 写操作语句（使用参数化）
        params_list: 每次执行的参数字典列表
        database:    目标数据库名称（None 时使用 settings.neo4j_database）
    """
    if not params_list:
        return

    driver = get_driver()
    db = database or settings.neo4j_database

    def _tx(tx):
        for params in params_list:
            tx.run(cypher, params)

    with driver.session(database=db) as session:
        session.execute_write(_tx)


# ── T16.5 · GraphRAG 写入操作 ─────────────────────────────────────────────────

def upsert_entities_batch(params_list: list[dict[str, Any]]) -> None:
    """
    T16.5 · 批量写入实体节点（MERGE 语义，自动去重）。

    同名实体已存在时：频次 +1，追加 doc_id / chunk_id 到列表（不重复）。
    同名实体不存在时：创建新节点，初始化所有属性。

    params 字段：name / type / description / doc_id / chunk_id
    """
    if not params_list:
        return
    cypher = """
    MERGE (e:Entity {name: $name})
    ON CREATE SET
        e.type        = $type,
        e.description = $description,
        e.frequency   = 1,
        e.doc_ids     = [$doc_id],
        e.chunk_ids   = [$chunk_id],
        e.created_at  = datetime()
    ON MATCH SET
        e.frequency = e.frequency + 1,
        e.doc_ids   = CASE WHEN $doc_id IN e.doc_ids
                          THEN e.doc_ids
                          ELSE e.doc_ids + [$doc_id] END,
        e.chunk_ids = CASE WHEN $chunk_id IN e.chunk_ids
                          THEN e.chunk_ids
                          ELSE e.chunk_ids + [$chunk_id] END,
        e.updated_at = datetime()
    """
    run_write_batch(cypher, params_list)


def upsert_relations_batch(params_list: list[dict[str, Any]]) -> None:
    """
    T16.5 · 批量写入关系边（MERGE 语义，自动去重，累加权重）。

    同一对实体之间的相同关系已存在时：weight 累加，追加 chunk_id。
    不存在时：创建新关系边，初始化属性。

    params 字段：source / relation / target / chunk_id / weight
    注意：source 和 target 必须是已存在的 Entity 节点，否则 MATCH 失败静默跳过。
    """
    if not params_list:
        return
    cypher = """
    MATCH (src:Entity {name: $source})
    MATCH (tgt:Entity {name: $target})
    MERGE (src)-[r:RELATED_TO {relation: $relation}]->(tgt)
    ON CREATE SET
        r.weight     = $weight,
        r.chunk_ids  = [$chunk_id],
        r.created_at = datetime()
    ON MATCH SET
        r.weight    = r.weight + $weight,
        r.chunk_ids = CASE WHEN $chunk_id IN r.chunk_ids
                         THEN r.chunk_ids
                         ELSE r.chunk_ids + [$chunk_id] END,
        r.updated_at = datetime()
    """
    run_write_batch(cypher, params_list)


def delete_by_doc_id(doc_id: str) -> None:
    """
    T16.7 · 按 doc_id 清理图谱数据。

    策略：从实体的 doc_ids 列表中移除该 doc_id，frequency -1。
    若某实体的 doc_ids 变为空列表（只属于这个文档），则连同关系一起删除节点。
    这样跨文档共享的实体不会误删。
    """
    cypher = """
    MATCH (e:Entity)
    WHERE $doc_id IN e.doc_ids
    SET e.doc_ids   = [x IN e.doc_ids WHERE x <> $doc_id],
        e.frequency = e.frequency - 1
    WITH e
    WHERE size(e.doc_ids) = 0
    DETACH DELETE e
    """
    run_write(cypher, {"doc_id": doc_id})


# ── T17.4 · 社区写回操作 ──────────────────────────────────────────────────────

def clear_communities() -> None:
    """
    删除所有 Community 节点及其关系。
    重建社区前调用，保证幂等。
    """
    run_write("MATCH (c:Community) DETACH DELETE c")
    # 同时清除实体上的 community_id 属性
    run_write("MATCH (e:Entity) REMOVE e.community_id")
    logger.info("[Neo4j] 已清除所有社区节点及 Entity.community_id")


def upsert_community(
    community_id: int,
    summary: str,
    entity_names: list[str],
    embedding: list[float],
) -> None:
    """
    T17.4 · 写入或更新单个 Community 节点。

    存储内容：
      - community_id：唯一标识（对应 leidenalg partition index）
      - summary：LLM 生成的主题摘要
      - entity_names：社区内实体名称列表
      - entity_count：实体数量
      - embedding：summary 的向量（用于 Global Query 相似度匹配）
    """
    cypher = """
    MERGE (c:Community {community_id: $community_id})
    SET c.summary      = $summary,
        c.entity_names = $entity_names,
        c.entity_count = $entity_count,
        c.embedding    = $embedding,
        c.level        = 0,
        c.updated_at   = datetime()
    """
    run_write(cypher, {
        "community_id":  community_id,
        "summary":       summary,
        "entity_names":  entity_names,
        "entity_count":  len(entity_names),
        "embedding":     embedding,
    })


def set_entity_communities(membership: dict[str, int]) -> None:
    """
    T17.4 · 批量将 community_id 写入 Entity 节点。

    Args:
        membership: {entity_name: community_id}
    """
    if not membership:
        return
    params_list = [
        {"name": name, "community_id": cid}
        for name, cid in membership.items()
    ]
    cypher = """
    MATCH (e:Entity {name: $name})
    SET e.community_id = $community_id
    """
    run_write_batch(cypher, params_list)
    logger.info(f"[Neo4j] 已更新 {len(params_list)} 个实体的 community_id")


def get_all_communities() -> list[dict[str, Any]]:
    """
    查询所有 Community 节点（含 embedding），用于 Global Query 相似度匹配。

    Returns:
        [{"community_id": int, "summary": str, "entity_names": [...], "embedding": [...]}]
    """
    return run_query(
        """
        MATCH (c:Community)
        RETURN c.community_id  AS community_id,
               c.summary       AS summary,
               c.entity_names  AS entity_names,
               c.entity_count  AS entity_count,
               c.embedding     AS embedding
        ORDER BY c.community_id
        """
    )
