"""
Phase 11 · 检索 API

T11.1  POST /retrieve  — 混合检索 → 可选重排 → RetrieveResponse
T11.2  过滤器支持      — 从 filters 字段提取 doc_id / source_type 过滤条件
"""

from fastapi import APIRouter, Depends, HTTPException
from loguru import logger
from sqlalchemy.orm import Session

from core.retriever.hybrid import HybridRetriever
from core.reranker import arerank
from database import get_db
from models.schemas import RetrieveRequest, RetrieveResponse

router = APIRouter()


def _extract_filters(filters: dict | None) -> tuple[str | None, str | None]:
    """
    T11.2：从 filters 字典中提取已支持的过滤条件。

    当前存储层（Qdrant / OpenSearch）支持：
      - doc_id:      限定只在该文档内检索
      - source_type: 限定来源类型（file / url / text）——记录日志，暂不下推

    Returns:
        (doc_id_filter, source_type_filter)
    """
    if not filters:
        return None, None

    doc_id = filters.get("doc_id")
    source_type = filters.get("source_type")

    if source_type:
        logger.debug(f"[retrieve] source_type 过滤暂不下推至存储层，将在结果层过滤: {source_type}")

    return doc_id, source_type


@router.post("/", response_model=RetrieveResponse)
async def retrieve(
    body: RetrieveRequest,
    db: Session = Depends(get_db),
) -> RetrieveResponse:
    """
    T11.1 · 混合检索端点

    流程：
      1. 解析过滤条件（T11.2）
      2. HybridRetriever 双路召回（向量 + BM25，RRF 融合）
         - use_reranker=True：召回 retrieval_top_k（50）条候选
         - use_reranker=False：直接召回 top_k 条
      3. 可选 Cross-Encoder 精排，取 top_k 条
      4. 可选 source_type 结果层过滤
      5. 返回 RetrieveResponse
    """
    logger.info(
        f"[retrieve] query={body.query[:60]!r} "
        f"top_k={body.top_k} use_reranker={body.use_reranker} "
        f"use_graph={body.use_graph} graph_mode={body.graph_mode} "
        f"filters={body.filters}"
    )

    doc_id_filter, source_type_filter = _extract_filters(body.filters)

    try:
        retriever = HybridRetriever(db=db)

        # use_reranker=True 时多召回候选，交给 reranker 精排
        # use_reranker=False 时直接按 top_k 截断
        candidate_k = None if body.use_reranker else body.top_k
        chunks = await retriever.search(
            query=body.query,
            top_k=candidate_k,
            doc_id_filter=doc_id_filter,
            use_graph=body.use_graph,
            graph_mode=body.graph_mode,
        )

        if body.use_reranker and chunks:
            chunks = await arerank(body.query, chunks, top_n=body.top_k)

        # source_type 结果层过滤（存储层暂不支持下推）
        if source_type_filter:
            chunks = [
                c for c in chunks
                if c.metadata.get("source_type") == source_type_filter
            ]

        # 确保不超过 top_k
        chunks = chunks[: body.top_k]

    except Exception as e:
        logger.exception(f"[retrieve] 检索失败: {e}")
        raise HTTPException(status_code=500, detail=f"检索失败: {e}")

    return RetrieveResponse(
        query=body.query,
        chunks=chunks,
        total=len(chunks),
    )
