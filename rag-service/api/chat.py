"""
Phase 13 · Chat API

T13.1  POST /chat      — 检索 → 重排 → 生成（流式 / 非流式）
T13.2  多轮对话历史    — history 字段拼入 messages
T13.3  GET  /chat/sources — 仅检索，不生成，快速预览命中片段
"""

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from loguru import logger
from sqlalchemy.orm import Session

from core.generator import build_messages, build_sources, get_generator
from core.reranker import arerank
from core.retriever.hybrid import HybridRetriever
from database import get_db
from models.schemas import (
    ChatRequest,
    ChatResponse,
    ChatStreamChunk,
    RetrievedChunk,
    RetrieveResponse,
)

router = APIRouter()


# ── 内部辅助：检索 + 重排 ─────────────────────────────────────────────────────

async def _retrieve_and_rerank(
    query: str,
    top_k: int,
    use_reranker: bool,
    filters: dict | None,
    db: Session,
    use_graph: bool = False,
    graph_mode: str = "auto",
) -> list[RetrievedChunk]:
    """
    共用检索逻辑（POST /chat 和 GET /chat/sources 均调用）。
    与 Phase 11 的 retrieve 端点逻辑一致，抽成函数避免重复。
    """
    doc_id_filter = (filters or {}).get("doc_id")

    retriever = HybridRetriever(db=db)
    candidate_k = None if use_reranker else top_k
    chunks = await retriever.search(
        query=query,
        top_k=candidate_k,
        doc_id_filter=doc_id_filter,
        use_graph=use_graph,
        graph_mode=graph_mode,
    )

    if use_reranker and chunks:
        chunks = await arerank(query, chunks, top_n=top_k)

    return chunks[:top_k]


# ── T13.1 · POST /chat ────────────────────────────────────────────────────────

@router.post("/", response_model=ChatResponse)
async def chat(
    body: ChatRequest,
    db: Session = Depends(get_db),
):
    """
    T13.1 · RAG 问答主入口

    流程：
      1. 检索 + 重排（复用 Phase 9/10）
      2. build_messages：把 chunk 内容拼入 system prompt，加入对话历史
      3. 根据 stream 参数选择流式 / 非流式返回

    T13.2 · 多轮历史：body.history 中的消息按顺序拼入 messages。
    """
    logger.info(
        f"[chat] query={body.query[:60]!r} "
        f"top_k={body.top_k} stream={body.stream} "
        f"history_len={len(body.history)}"
    )

    try:
        chunks = await _retrieve_and_rerank(
            query=body.query,
            top_k=body.top_k,
            use_reranker=body.use_reranker,
            filters=body.filters,
            db=db,
            use_graph=body.use_graph,
            graph_mode=body.graph_mode,
        )
    except Exception as e:
        logger.exception(f"[chat] 检索失败: {e}")
        raise HTTPException(status_code=500, detail=f"检索失败: {e}")

    messages, used_chunks = build_messages(body.query, chunks, body.history)
    sources = build_sources(used_chunks)
    generator = get_generator()

    # ── T12.5 · 流式输出 ──────────────────────────────────────────────────────
    if body.stream:
        async def _event_stream():
            try:
                async for delta in generator.stream_generate(messages):
                    event = ChatStreamChunk(delta=delta, done=False)
                    yield f"data: {event.model_dump_json()}\n\n"
            except Exception as e:
                logger.exception(f"[chat] 流式生成失败: {e}")
                error_event = ChatStreamChunk(delta="", done=True, sources=[])
                yield f"data: {error_event.model_dump_json()}\n\n"
                return

            # 最后一帧携带溯源信息
            final = ChatStreamChunk(delta="", done=True, sources=sources)
            yield f"data: {final.model_dump_json()}\n\n"

        return StreamingResponse(
            _event_stream(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    # ── T12.6 · 非流式输出 ────────────────────────────────────────────────────
    try:
        answer = await generator.generate(messages)
    except Exception as e:
        logger.exception(f"[chat] 生成失败: {e}")
        raise HTTPException(status_code=500, detail=f"生成失败: {e}")

    return ChatResponse(answer=answer, sources=sources, query=body.query)


# ── T13.3 · GET /chat/sources ─────────────────────────────────────────────────

@router.get("/sources", response_model=RetrieveResponse)
async def chat_sources(
    query: str = Query(..., min_length=1, description="检索 query"),
    top_k: int = Query(default=5, ge=1, le=20),
    use_reranker: bool = Query(default=True),
    doc_id: str | None = Query(default=None, description="限定文档 ID"),
    db: Session = Depends(get_db),
) -> RetrieveResponse:
    """
    T13.3 · 仅检索，不生成。

    快速预览当前 query 会命中哪些文档片段，用于调试或前端展示"参考来源"。
    返回格式与 POST /retrieve 一致（RetrieveResponse）。
    """
    logger.info(f"[chat/sources] query={query[:60]!r} top_k={top_k}")

    filters = {"doc_id": doc_id} if doc_id else None

    try:
        chunks = await _retrieve_and_rerank(
            query=query,
            top_k=top_k,
            use_reranker=use_reranker,
            filters=filters,
            db=db,
        )
    except Exception as e:
        logger.exception(f"[chat/sources] 检索失败: {e}")
        raise HTTPException(status_code=500, detail=f"检索失败: {e}")

    return RetrieveResponse(query=query, chunks=chunks, total=len(chunks))
