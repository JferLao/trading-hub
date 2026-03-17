"""
T9.3  RRF 融合（Reciprocal Rank Fusion，k=60）
T9.4  加权融合（归一化向量分 × α + 归一化 BM25 分 × (1-α)）
T9.5  HybridRetriever 主入口：embed → 并发双路检索 → 融合
T19.1 三路 RRF 融合扩展：rrf_merge 支持可变路数，HybridRetriever 新增 use_graph 参数

并发策略（方案 A）：
  1. embed_one          在 to_thread 中执行（同步 API 调用，避免阻塞事件循环）
  2. Qdrant search_raw  在 to_thread 中执行          ┐ asyncio.gather 并发
     OpenSearch search  在 to_thread 中执行          ┤
     GraphRetriever     async 直接并发               ┘（use_graph=True 时）
  3. PostgreSQL 内容补全  在主 async 上下文中执行（线程安全，无 Session 竞争）
  4. 融合排序
"""

import asyncio
from typing import Literal

from loguru import logger
from sqlalchemy.orm import Session

from config import settings
from core.embedder import get_embedder
from core.retriever.bm25_retriever import BM25Retriever
from core.retriever.vector_retriever import VectorRetriever
from models.schemas import RetrievedChunk


# ── T9.3 / T19.1 · RRF 融合（支持可变路数） ──────────────────────────────────

def rrf_merge(
    *result_lists: list[RetrievedChunk],
    k: int = 60,
    top_k: int | None = None,
) -> list[RetrievedChunk]:
    """
    Reciprocal Rank Fusion，支持任意路数。

    对每路结果按排名计算贡献：score += 1 / (k + rank)。
    同一 chunk_id 在多路均出现时分数叠加，形成多路奖励效果。
    最终按融合分降序排列，截取 top_k 条。

    Args:
        *result_lists:  任意数量的 RetrievedChunk 列表（每路已按相关度降序）
        k:              RRF 平滑参数，论文原始值 60
        top_k:          截取条数；None 表示返回全部

    Returns:
        融合后的 RetrievedChunk 列表，score 字段已替换为 RRF 分。
    """
    scores: dict[str, float] = {}
    chunks: dict[str, RetrievedChunk] = {}

    for result_list in result_lists:
        for rank, chunk in enumerate(result_list, start=1):
            scores[chunk.chunk_id] = scores.get(chunk.chunk_id, 0.0) + 1.0 / (k + rank)
            chunks.setdefault(chunk.chunk_id, chunk)

    sorted_ids = sorted(scores, key=scores.__getitem__, reverse=True)
    if top_k is not None:
        sorted_ids = sorted_ids[:top_k]

    return [
        chunks[cid].model_copy(update={"score": scores[cid]})
        for cid in sorted_ids
    ]


# ── T9.4 · 加权融合（备选策略） ───────────────────────────────────────────────

def weighted_merge(
    vector_results: list[RetrievedChunk],
    bm25_results: list[RetrievedChunk],
    *,
    alpha: float = 0.6,
    top_k: int | None = None,
) -> list[RetrievedChunk]:
    """
    归一化加权融合（T9.3 的备选策略）。

    向量分为余弦相似度（0-1），BM25 分无上界；
    两路各自除以本路最大值归一化后加权：
        score = alpha × norm_vector_score + (1 - alpha) × norm_bm25_score

    只出现在一路的 chunk，另一路得分视为 0，仍参与排名。

    Args:
        alpha:  向量路权重（0-1，默认 0.6）；BM25 路权重 = 1 - alpha
        top_k:  截取条数；None 表示返回全部
    """
    def _normalize(results: list[RetrievedChunk]) -> dict[str, float]:
        if not results:
            return {}
        max_score = max(r.score for r in results) or 1.0
        return {r.chunk_id: r.score / max_score for r in results}

    v_norm = _normalize(vector_results)
    b_norm = _normalize(bm25_results)

    # 去重合并，先出现的保留（content 等字段以向量路为准）
    chunks: dict[str, RetrievedChunk] = {}
    for r in vector_results + bm25_results:
        chunks.setdefault(r.chunk_id, r)

    scores: dict[str, float] = {
        cid: alpha * v_norm.get(cid, 0.0) + (1.0 - alpha) * b_norm.get(cid, 0.0)
        for cid in chunks
    }

    sorted_ids = sorted(scores, key=scores.__getitem__, reverse=True)
    if top_k is not None:
        sorted_ids = sorted_ids[:top_k]

    return [
        chunks[cid].model_copy(update={"score": scores[cid]})
        for cid in sorted_ids
    ]


# ── T9.5 · 混合检索主入口 ─────────────────────────────────────────────────────

class HybridRetriever:
    """
    混合检索主入口（向量 + BM25 双路召回 + 可选 GraphRAG 三路融合）。

    Usage:
        retriever = HybridRetriever(db=db)
        chunks = await retriever.search(query="...", top_k=10)
        chunks = await retriever.search(query="...", use_graph=True, graph_mode="auto")
    """

    def __init__(self, db: Session) -> None:
        self.db = db
        self.vector = VectorRetriever()
        self.bm25 = BM25Retriever()
        self.embedder = get_embedder()

    async def search(
        self,
        query: str,
        top_k: int | None = None,
        doc_id_filter: str | None = None,
        strategy: Literal["rrf", "weighted"] = "rrf",
        use_graph: bool = False,
        graph_mode: str = "auto",
    ) -> list[RetrievedChunk]:
        """
        执行混合检索，返回融合后的结果列表。

        Args:
            query:          用户查询文本
            top_k:          返回结果数；None 时使用 config.retrieval_top_k
            doc_id_filter:  限定只在此文档内检索（可选，仅影响向量和 BM25 路）
            strategy:       融合策略，"rrf"（默认）或 "weighted"
            use_graph:      是否启用 GraphRAG 三路融合（T19.1）
            graph_mode:     图检索模式，"local" | "global" | "auto"

        Returns:
            按融合分降序排列的 RetrievedChunk 列表。
        """
        k = top_k if top_k is not None else settings.retrieval_top_k

        # ── Step 1：Query Embedding ──────────────────────────────────────────
        logger.debug(f"[HybridRetriever] embedding query: {query[:60]!r}")
        query_vector: list[float] = await asyncio.to_thread(
            self.embedder.embed_one, query
        )

        # ── Step 2：并发多路检索 ─────────────────────────────────────────────
        logger.debug(
            f"[HybridRetriever] retrieval top_k={k} "
            f"use_graph={use_graph} graph_mode={graph_mode}"
        )
        gather_tasks = [
            asyncio.to_thread(self.vector.search_raw, query_vector, k, doc_id_filter),
            asyncio.to_thread(self.bm25.search, query, k, doc_id_filter),
        ]
        if use_graph:
            from core.graph import GraphRetriever
            graph_retriever = GraphRetriever(db=self.db, mode=graph_mode)
            gather_tasks.append(graph_retriever.retrieve(query, top_k=k))

        gathered = await asyncio.gather(*gather_tasks)
        v_raw, bm25_results = gathered[0], gathered[1]
        graph_results: list[RetrievedChunk] = gathered[2] if use_graph else []

        # ── Step 3：PostgreSQL 内容补全 ──────────────────────────────────────
        vector_results = self.vector.enrich(v_raw, self.db)

        logger.debug(
            f"[HybridRetriever] vector={len(vector_results)} "
            f"bm25={len(bm25_results)} graph={len(graph_results)} "
            f"strategy={strategy}"
        )

        # ── Step 4：融合排序 ─────────────────────────────────────────────────
        if strategy == "rrf":
            if use_graph and graph_results:
                return rrf_merge(vector_results, bm25_results, graph_results, k=60, top_k=k)
            return rrf_merge(vector_results, bm25_results, k=60, top_k=k)

        # weighted 策略仅支持双路（向量 + BM25），graph 结果不参与加权融合
        return weighted_merge(
            vector_results,
            bm25_results,
            alpha=settings.hybrid_alpha,
            top_k=k,
        )
