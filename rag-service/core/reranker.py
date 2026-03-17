"""
T10.1  Cross-Encoder 模型加载（单例 + 懒加载 + 服务启动预热）
T10.2  Reranker 推理（同步 rerank + 异步 arerank）
T10.3  Source attribution 构建（rerank 结果 → SourceAttribution 列表）

Cross-Encoder 工作原理：
  Bi-Encoder（Phase 9 向量检索）把 query 和 document 分别编码成向量，
  再算余弦相似度——速度快，但 query 和 document 之间没有交互。

  Cross-Encoder 把 (query, document) 拼成一个输入，让 BERT 同时看两段文本，
  输出一个相关性分数——精度高，但无法预计算，只能在检索后对候选集精排。

典型用法：
  Phase 9 先用向量 + BM25 召回 top-50（粗排，快）
  Phase 10 再用 Cross-Encoder 对 top-50 精排，取 top-5（精排，慢但准）
"""

import asyncio
from typing import TYPE_CHECKING

from loguru import logger

from config import settings
from models.schemas import RetrievedChunk, SourceAttribution

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder as _CrossEncoderType


# ── 单例 ──────────────────────────────────────────────────────────────────────

_reranker: "_CrossEncoderType | None" = None


def get_reranker() -> "_CrossEncoderType":
    """
    返回全局 CrossEncoder 单例，首次调用时加载模型。

    模型路径从 config.reranker_model 读取，默认：
      cross-encoder/ms-marco-MiniLM-L-6-v2
    （~85MB，首次运行自动从 HuggingFace 下载并缓存）
    """
    global _reranker
    if _reranker is None:
        from sentence_transformers import CrossEncoder
        logger.info(f"[Reranker] 加载模型: {settings.reranker_model}")
        _reranker = CrossEncoder(settings.reranker_model)
        logger.info("[Reranker] 模型加载完成")
    return _reranker


# ── T10.1 · 预热 ──────────────────────────────────────────────────────────────

def warm_up() -> None:
    """
    服务启动时调用，触发模型加载并跑一次 dummy 推理。
    若 RERANKER_ENABLED=false 则跳过。
    """
    if not settings.reranker_enabled:
        logger.info("[Reranker] 已禁用（RERANKER_ENABLED=false），跳过预热")
        return
    try:
        model = get_reranker()
        model.predict([("warm-up query", "warm-up document")])
        logger.info("[Reranker] 预热完成，模型已就绪")
    except Exception as e:
        logger.warning(f"[Reranker] 预热失败（服务仍可运行，但首次重排会较慢）: {e}")


# ── T10.2 · 推理 ──────────────────────────────────────────────────────────────

def rerank(
    query: str,
    chunks: list[RetrievedChunk],
    top_n: int | None = None,
) -> list[RetrievedChunk]:
    """
    对候选 chunk 列表做 Cross-Encoder 精排（同步版本）。
    若 RERANKER_ENABLED=false，直接按原顺序截取 top_n 返回。
    """
    if not chunks:
        return []

    n = top_n if top_n is not None else settings.rerank_top_n

    if not settings.reranker_enabled:
        return chunks[:n]
    model = get_reranker()

    # 构建输入 pair：每个 pair = [query, chunk_content]
    pairs = [[query, c.content] for c in chunks]

    # 批量推理，返回 numpy array，每个值是相关性 logit（无上界）
    scores = model.predict(pairs)

    # 按分数降序排列，取 top_n
    ranked = sorted(
        zip(scores.tolist(), chunks),
        key=lambda x: x[0],
        reverse=True,
    )[:n]

    logger.debug(
        f"[Reranker] {len(chunks)} → {len(ranked)} chunks, "
        f"top score={ranked[0][0]:.4f}" if ranked else "[Reranker] 无结果"
    )

    return [
        chunk.model_copy(update={"score": float(score)})
        for score, chunk in ranked
    ]


async def arerank(
    query: str,
    chunks: list[RetrievedChunk],
    top_n: int | None = None,
) -> list[RetrievedChunk]:
    """
    rerank 的异步包装版本。

    CrossEncoder.predict() 是 CPU 密集型同步调用，直接在 async 函数里调用
    会阻塞整个事件循环。用 asyncio.to_thread 放入线程池执行。

    用法（在 FastAPI 路由或 HybridRetriever 中）：
        results = await arerank(query, chunks, top_n=5)
    """
    return await asyncio.to_thread(rerank, query, chunks, top_n)


# ── T10.3 · Source Attribution ────────────────────────────────────────────────

def build_attributions(chunks: list[RetrievedChunk]) -> list[SourceAttribution]:
    """
    将精排后的 chunk 列表转换为 SourceAttribution 溯源列表。

    SourceAttribution 用于 ChatResponse.sources 字段，让用户知道
    答案是基于哪些文档片段生成的。

    snippet 取 content 前 200 字，足够展示上下文又不过长。

    Args:
        chunks: rerank() 返回的精排结果（通常 top-5）

    Returns:
        SourceAttribution 列表，顺序与输入一致（已按相关性降序）
    """
    return [
        SourceAttribution(
            chunk_id=c.chunk_id,
            doc_id=c.doc_id,
            source=c.source,
            chunk_index=c.chunk_index,
            snippet=c.content[:200],
        )
        for c in chunks
    ]
