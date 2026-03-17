"""
T9.2 · BM25 检索器

调用 OpenSearch bm25_search 进行关键词全文检索。
OpenSearch 文档中已存储完整 content，无需额外 DB 查询。
整个 search() 为同步方法，适合放入 asyncio.to_thread 与向量检索并发执行。
"""

from models.schemas import RetrievedChunk
from storage import opensearch_client


class BM25Retriever:
    """BM25 全文检索器，封装 OpenSearch 查询。"""

    def search(
        self,
        query: str,
        top_k: int,
        doc_id_filter: str | None = None,
    ) -> list[RetrievedChunk]:
        """
        执行 BM25 全文检索。

        OpenSearch 文档中存储了完整 content，直接组装 RetrievedChunk 返回。
        适合放入 asyncio.to_thread 与向量检索并发执行。

        source 字段优先级：
          metadata["filename"] > metadata["url"] > None
        """
        raw = opensearch_client.bm25_search(query, top_k, doc_id_filter)
        if not raw:
            return []

        results: list[RetrievedChunk] = []
        for r in raw:
            meta: dict = r.get("metadata", {})
            source = meta.get("filename") or meta.get("url") or None

            results.append(
                RetrievedChunk(
                    chunk_id=r["chunk_id"],
                    doc_id=r["doc_id"],
                    content=r["content"],
                    score=r["score"],
                    source=source,
                    chunk_index=r["chunk_index"],
                    metadata=meta,
                )
            )

        return results
