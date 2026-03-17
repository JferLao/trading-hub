"""
T18.1  Query 实体识别：LLM 从查询中提取关键实体名，与 Neo4j 做模糊匹配
T18.2  邻域子图召回：Cypher 可变长路径遍历，收集实体 + 关系 + chunk_ids
T18.3  LocalRetriever.retrieve()：子图格式化 → RetrievedChunk 列表

数据流：
  query
    ↓ extract_query_entities()     LLM 提取候选 → Neo4j 模糊匹配
  entity_names: list[str]
    ↓ get_subgraph()               Cypher *0..hop_depth 遍历
  SubGraph（实体详情 + 关系三元组 + chunk_ids）
    ↓ LocalRetriever.retrieve()   格式化图上下文 + PostgreSQL 补全 chunk 内容
  list[RetrievedChunk]（source="graph:local"）
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from dataclasses import dataclass, field

from loguru import logger
from openai import AsyncOpenAI
from sqlalchemy.orm import Session

from config import settings
import storage.neo4j_client as neo4j_store
from models.schemas import RetrievedChunk


# ── T18.1 · 查询实体识别 ──────────────────────────────────────────────────────

_ENTITY_EXTRACT_SYSTEM = """\
你是信息检索专家。从用户查询中提取关键实体名称（人名、机构名、产品名、概念名等）。
以 JSON 格式返回：{"entities": ["实体1", "实体2", ...]}
最多返回 5 个最重要的实体，没有实体时返回空列表。"""


async def extract_query_entities(query: str) -> list[str]:
    """
    T18.1 · 从查询中识别关键实体，与 Neo4j 实体做模糊匹配。

    流程：
      1. LLM 从查询中提取候选实体名称
      2. 精确匹配 Neo4j Entity 节点
      3. 包含匹配（双向 CONTAINS）补充精确匹配未覆盖的候选

    Args:
        query: 用户查询文本

    Returns:
        匹配到的 Neo4j 实体名称列表
    """
    # Step 1: LLM 提取候选
    api_key = settings.llm_api_key or settings.qwen_api_key or "placeholder"
    client = AsyncOpenAI(api_key=api_key, base_url=settings.llm_base_url)

    try:
        resp = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": _ENTITY_EXTRACT_SYSTEM},
                {"role": "user", "content": query},
            ],
            response_format={"type": "json_object"},
            max_tokens=200,
            temperature=0.0,
        )
        data = json.loads(resp.choices[0].message.content or "{}")
        candidates: list[str] = data.get("entities", [])
    except Exception as e:
        logger.warning(f"[local_retriever] 实体识别失败: {e}")
        candidates = []

    if not candidates:
        return []

    # Step 2: Neo4j 模糊匹配
    matched = await asyncio.to_thread(_fuzzy_match_entities, candidates)
    logger.info(f"[local_retriever] 候选实体={candidates} → 匹配={matched}")
    return matched


def _fuzzy_match_entities(candidates: list[str]) -> list[str]:
    """
    将 LLM 提取的候选实体与 Neo4j 中的实体名做模糊匹配。

    匹配策略（按优先级）：
      1. 精确匹配（IN 查询，最快）
      2. 包含匹配（CONTAINS，双向，每个候选最多补充 3 个）
    """
    if not candidates:
        return []

    # 精确匹配
    exact_rows = neo4j_store.run_query(
        "MATCH (e:Entity) WHERE e.name IN $names RETURN e.name AS name",
        {"names": candidates},
    )
    exact_set = {r["name"] for r in exact_rows}
    matched: list[str] = list(exact_set)

    # 包含匹配（补充未精确匹配的候选）
    for candidate in candidates:
        if candidate in exact_set:
            continue
        fuzzy_rows = neo4j_store.run_query(
            """
            MATCH (e:Entity)
            WHERE toLower(e.name) CONTAINS toLower($c)
               OR toLower($c) CONTAINS toLower(e.name)
            RETURN e.name AS name
            LIMIT 3
            """,
            {"c": candidate},
        )
        for r in fuzzy_rows:
            name = r["name"]
            if name not in matched:
                matched.append(name)

    return matched


# ── T18.2 · 邻域子图召回 ──────────────────────────────────────────────────────

@dataclass
class SubGraph:
    entity_names: list[str] = field(default_factory=list)
    entity_details: list[dict] = field(default_factory=list)      # [{name, type, description}]
    relations: list[tuple[str, str, str]] = field(default_factory=list)  # (src, rel, tgt)
    chunk_ids: list[str] = field(default_factory=list)


def get_subgraph(
    entity_names: list[str],
    hop_depth: int | None = None,
) -> SubGraph:
    """
    T18.2 · 以 entity_names 为种子，遍历 hop_depth 跳邻域，返回子图。

    Cypher 使用 `RELATED_TO*0..{depth}` 可变长路径：
      - *0 包含种子节点本身
      - *1..depth 覆盖最多 depth 跳的邻居

    Args:
        entity_names: 种子实体名称列表
        hop_depth:    遍历深度（None 时用 config.graph_hop_depth）

    Returns:
        SubGraph 含实体详情 + 关系三元组 + 关联 chunk_ids
    """
    depth = hop_depth if hop_depth is not None else settings.graph_hop_depth

    if not entity_names:
        return SubGraph()

    # 查询 hop_depth 跳内所有实体（含种子）
    # *0..depth 包含种子自身（0跳）+ 最多 depth 跳邻居
    nodes_result = neo4j_store.run_query(
        f"""
        MATCH (seed:Entity)-[:RELATED_TO*0..{depth}]-(neighbor:Entity)
        WHERE seed.name IN $names
        RETURN DISTINCT
            neighbor.name        AS name,
            neighbor.type        AS type,
            neighbor.description AS description,
            neighbor.chunk_ids   AS chunk_ids
        LIMIT 50
        """,
        {"names": entity_names},
    )

    node_names = [r["name"] for r in nodes_result if r.get("name")]
    if not node_names:
        return SubGraph()

    # 查询子图内部关系（两端都在子图内）
    rels_result = neo4j_store.run_query(
        """
        MATCH (src:Entity)-[r:RELATED_TO]->(tgt:Entity)
        WHERE src.name IN $names AND tgt.name IN $names
        RETURN src.name AS source, r.relation AS relation, tgt.name AS target
        LIMIT 100
        """,
        {"names": node_names},
    )

    # 聚合 chunk_ids（去重，保持顺序）
    seen: set[str] = set()
    all_chunk_ids: list[str] = []
    for r in nodes_result:
        for cid in r.get("chunk_ids") or []:
            if cid not in seen:
                seen.add(cid)
                all_chunk_ids.append(cid)

    return SubGraph(
        entity_names=node_names,
        entity_details=[
            {
                "name":        r["name"],
                "type":        r.get("type") or "concept",
                "description": r.get("description") or "",
            }
            for r in nodes_result if r.get("name")
        ],
        relations=[
            (r["source"], r["relation"], r["target"])
            for r in rels_result
        ],
        chunk_ids=all_chunk_ids[:200],
    )


# ── T18.3 · Local Query 上下文格式化 ─────────────────────────────────────────

def _format_subgraph_text(subgraph: SubGraph) -> str:
    """将子图格式化为 LLM 可读的上下文文本。"""
    entities_text = "\n".join(
        f"- {e['name']}（{e['type']}）：{e['description']}"
        for e in subgraph.entity_details[:20]
        if e.get("description")
    ) or "（无实体描述）"

    rels_text = "\n".join(
        f"- {src} → {rel} → {tgt}"
        for src, rel, tgt in subgraph.relations[:30]
    ) or "（无内部关系）"

    return (
        "【知识图谱上下文】\n\n"
        f"实体信息：\n{entities_text}\n\n"
        f"实体关系：\n{rels_text}"
    )


class LocalRetriever:
    """
    T18.3 · Local Query 检索器。

    流程：
      query → 实体识别 → 子图召回 → 图上下文合成（1个 synthetic chunk）
            + PostgreSQL chunk 补全（最多 top_k 个原始 chunk）
    """

    def __init__(self, db: Session) -> None:
        self.db = db

    async def retrieve(
        self,
        query: str,
        top_k: int = 10,
    ) -> list[RetrievedChunk]:
        """
        执行 Local Query，返回图谱上下文 chunk + 关联原始 chunk。

        Args:
            query: 用户查询
            top_k: 从 PostgreSQL 补全的原始 chunk 最大数量

        Returns:
            RetrievedChunk 列表，source="graph:local"
        """
        # Step 1: 实体识别
        entity_names = await extract_query_entities(query)
        if not entity_names:
            logger.info("[LocalRetriever] 未识别到实体，返回空")
            return []

        # Step 2: 子图召回
        subgraph = await asyncio.to_thread(get_subgraph, entity_names)
        if not subgraph.entity_names:
            logger.info("[LocalRetriever] 子图为空，返回空")
            return []

        results: list[RetrievedChunk] = []

        # Step 3a: 图谱上下文合成为 1 个 synthetic chunk
        graph_text = _format_subgraph_text(subgraph)
        graph_chunk_id = "graph:local:" + hashlib.md5(
            "|".join(sorted(entity_names)).encode()
        ).hexdigest()[:8]

        results.append(RetrievedChunk(
            chunk_id=graph_chunk_id,
            doc_id="graph",
            content=graph_text,
            score=1.0,
            source="graph:local",
            chunk_index=0,
            metadata={
                "entity_names":   entity_names,
                "subgraph_nodes": len(subgraph.entity_names),
                "subgraph_edges": len(subgraph.relations),
                "hop_depth":      settings.graph_hop_depth,
            },
        ))

        # Step 3b: PostgreSQL 补全关联原始 chunk
        if subgraph.chunk_ids:
            real_chunks = await asyncio.to_thread(
                self._fetch_chunks_from_db,
                subgraph.chunk_ids[:top_k],
            )
            results.extend(real_chunks)

        logger.info(
            f"[LocalRetriever] 实体={entity_names} "
            f"子图={len(subgraph.entity_names)}节点/{len(subgraph.relations)}边 "
            f"chunks={len(results)}（含1个graph+{len(results)-1}个原始）"
        )
        return results

    def _fetch_chunks_from_db(self, chunk_ids: list[str]) -> list[RetrievedChunk]:
        """从 PostgreSQL 查询 chunk 内容，转换为 RetrievedChunk。"""
        from models.db import Chunk

        rows = self.db.query(Chunk).filter(Chunk.id.in_(chunk_ids)).all()
        id_to_row = {r.id: r for r in rows}

        result: list[RetrievedChunk] = []
        for cid in chunk_ids:
            row = id_to_row.get(cid)
            if row is None:
                continue
            result.append(RetrievedChunk(
                chunk_id=row.id,
                doc_id=row.doc_id,
                content=row.content,
                score=0.8,          # 图谱关联 chunk 固定较高分
                source="graph:local",
                chunk_index=row.chunk_index,
                metadata=row.metadata_ or {},
            ))
        return result
