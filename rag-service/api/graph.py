"""
T19.3 · 图谱管理 API

POST /graph/build              — 触发指定文档（或全库）的图谱抽取 Celery 任务
GET  /graph/stats              — 返回节点数、边数、社区数、各文档 graph_status
GET  /graph/entity/{name}      — 查询实体详情 + 邻居列表
POST /graph/communities/rebuild — 重新跑社区检测（在后台线程异步执行）
"""

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path
from loguru import logger
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

import storage.neo4j_client as neo4j_store
from database import get_db

router = APIRouter()


# ── 请求 / 响应 Schema ────────────────────────────────────────────────────────

class BuildRequest(BaseModel):
    doc_ids: list[str] | None = Field(
        None, description="指定文档 ID 列表；不传则触发所有 graph_status=pending 的文档"
    )


class BuildResponse(BaseModel):
    triggered: int = Field(..., description="触发任务的文档数量")
    doc_ids: list[str] = Field(..., description="已触发任务的文档 ID 列表")


class GraphStats(BaseModel):
    entity_count: int
    relation_count: int
    community_count: int
    doc_graph_status: dict[str, int] = Field(
        ..., description="{status: count}，例如 {'done': 5, 'pending': 2}"
    )


class EntityDetail(BaseModel):
    name: str
    type: str
    description: str
    frequency: int
    community_id: int | None
    doc_ids: list[str]
    neighbors: list[dict[str, Any]] = Field(
        ..., description="[{name, relation, direction}, ...]"
    )


class RebuildResponse(BaseModel):
    status: str
    message: str


# ── POST /graph/build ─────────────────────────────────────────────────────────

@router.post("/build", response_model=BuildResponse)
async def build_graph(
    body: BuildRequest,
    db: Session = Depends(get_db),
) -> BuildResponse:
    """
    触发文档图谱抽取 Celery 任务。

    - 指定 doc_ids：只触发这些文档
    - 不指定 doc_ids：触发所有 graph_status=pending 的文档
    """
    from models.db import Document

    try:
        from tasks.graph_tasks import extract_graph_for_doc
    except Exception as e:
        raise HTTPException(status_code=503, detail=f"Celery 任务不可用（Redis 未启动？）: {e}")

    if body.doc_ids:
        target_ids = body.doc_ids
    else:
        # 查询所有待处理文档
        rows = (
            db.query(Document.id)
            .filter(Document.graph_status == "pending")
            .all()
        )
        target_ids = [r.id for r in rows]

    if not target_ids:
        return BuildResponse(triggered=0, doc_ids=[])

    for doc_id in target_ids:
        extract_graph_for_doc.delay(doc_id)
        logger.info(f"[graph/build] 已触发图谱任务: doc_id={doc_id}")

    return BuildResponse(triggered=len(target_ids), doc_ids=target_ids)


# ── GET /graph/stats ──────────────────────────────────────────────────────────

@router.get("/stats", response_model=GraphStats)
async def get_graph_stats(db: Session = Depends(get_db)) -> GraphStats:
    """返回 Neo4j 图谱统计 + PostgreSQL 文档 graph_status 分布。"""
    try:
        entity_count = neo4j_store.run_query(
            "MATCH (e:Entity) RETURN count(e) AS cnt"
        )[0]["cnt"]

        relation_count = neo4j_store.run_query(
            "MATCH ()-[r:RELATED_TO]->() RETURN count(r) AS cnt"
        )[0]["cnt"]

        community_count = neo4j_store.run_query(
            "MATCH (c:Community) RETURN count(c) AS cnt"
        )[0]["cnt"]
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Neo4j 查询失败: {e}")

    # PostgreSQL graph_status 分布
    from models.db import Document
    from sqlalchemy import func

    status_rows = (
        db.query(Document.graph_status, func.count(Document.id))
        .group_by(Document.graph_status)
        .all()
    )
    doc_graph_status = {row[0]: row[1] for row in status_rows}

    return GraphStats(
        entity_count=entity_count,
        relation_count=relation_count,
        community_count=community_count,
        doc_graph_status=doc_graph_status,
    )


# ── GET /graph/entity/{name} ──────────────────────────────────────────────────

@router.get("/entity/{name}", response_model=EntityDetail)
async def get_entity(
    name: str = Path(..., description="实体名称"),
) -> EntityDetail:
    """查询实体详情 + 邻居节点列表。"""
    rows = neo4j_store.run_query(
        """
        MATCH (e:Entity {name: $name})
        RETURN e.name        AS name,
               e.type        AS type,
               e.description AS description,
               e.frequency   AS frequency,
               e.community_id AS community_id,
               e.doc_ids     AS doc_ids
        """,
        {"name": name},
    )
    if not rows:
        raise HTTPException(status_code=404, detail=f"实体 '{name}' 不存在")

    entity = rows[0]

    # 查询出向邻居
    out_rows = neo4j_store.run_query(
        """
        MATCH (e:Entity {name: $name})-[r:RELATED_TO]->(n:Entity)
        RETURN n.name AS name, r.relation AS relation, 'out' AS direction
        LIMIT 20
        """,
        {"name": name},
    )
    # 查询入向邻居
    in_rows = neo4j_store.run_query(
        """
        MATCH (e:Entity {name: $name})<-[r:RELATED_TO]-(n:Entity)
        RETURN n.name AS name, r.relation AS relation, 'in' AS direction
        LIMIT 20
        """,
        {"name": name},
    )
    neighbors = out_rows + in_rows

    return EntityDetail(
        name=entity["name"],
        type=entity.get("type") or "concept",
        description=entity.get("description") or "",
        frequency=entity.get("frequency") or 1,
        community_id=entity.get("community_id"),
        doc_ids=entity.get("doc_ids") or [],
        neighbors=neighbors,
    )


# ── POST /graph/communities/rebuild ───────────────────────────────────────────

@router.post("/communities/rebuild", response_model=RebuildResponse)
async def rebuild_communities(
    resolution: float = 1.0,
) -> RebuildResponse:
    """
    重新运行社区检测（在后台异步执行，避免阻塞请求）。

    等效于命令行运行 `python scripts/build_communities.py --resolution {resolution}`。
    社区构建可能需要数分钟，接口立即返回，通过 GET /graph/stats 观察 community_count 变化。
    """
    async def _run_rebuild():
        try:
            from core.graph.graph_builder import export_to_igraph
            from core.graph.community import detect_communities, build_community_data, summarize_communities
            from core.embedder import get_embedder

            g = await asyncio.to_thread(export_to_igraph)
            if g.vcount() == 0:
                logger.warning("[graph/communities/rebuild] 图谱为空，跳过")
                return

            membership = await asyncio.to_thread(detect_communities, g, resolution)
            communities = await asyncio.to_thread(build_community_data, g, membership)
            summaries = await summarize_communities(communities)

            embedder = get_embedder()
            summary_texts = [summaries.get(cd.community_id, "") for cd in communities]
            all_embeddings: list[list[float]] = []
            for i in range(0, len(summary_texts), 10):
                vecs = await asyncio.to_thread(embedder.embed_batch, summary_texts[i:i+10])
                all_embeddings.extend(vecs)

            await asyncio.to_thread(neo4j_store.clear_communities)
            for cd, embedding in zip(communities, all_embeddings):
                summary = summaries.get(cd.community_id, "")
                await asyncio.to_thread(
                    neo4j_store.upsert_community,
                    cd.community_id, summary, cd.entity_names, embedding,
                )
            await asyncio.to_thread(neo4j_store.set_entity_communities, membership)

            logger.info(f"[graph/communities/rebuild] 完成，社区数={len(communities)}")
        except Exception as e:
            logger.exception(f"[graph/communities/rebuild] 失败: {e}")

    asyncio.create_task(_run_rebuild())

    return RebuildResponse(
        status="accepted",
        message=f"社区重建任务已在后台启动（resolution={resolution}），"
                "请稍后通过 GET /graph/stats 查看 community_count 变化",
    )
