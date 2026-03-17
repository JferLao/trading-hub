"""
T9.1 · 向量检索器

两步设计（方案 A）：
  1. search_raw  —— 仅执行 Qdrant 查询，无 DB 访问，可安全放入 asyncio.to_thread
  2. enrich      —— 从 PostgreSQL 批量补全完整 content，在主 async 上下文中调用

原因：Qdrant payload 仅存前 200 字符的 content_preview，RetrievedChunk.content
需要完整文本；PostgreSQL IN 查询在 top_k=50 规模下性能无问题。
"""

from typing import Any

from sqlalchemy.orm import Session

from models.db import Chunk
from models.schemas import RetrievedChunk
from storage import qdrant_client


class VectorRetriever:
    """向量相似度检索器，封装 Qdrant 查询 + PostgreSQL 内容补全。"""

    def search_raw(
        self,
        query_vector: list[float],
        top_k: int,
        doc_id_filter: str | None = None,
    ) -> list[dict[str, Any]]:
        """
        仅执行 Qdrant 向量检索，不访问数据库。

        适合放入 asyncio.to_thread 与 BM25 并发执行。

        Returns:
            Qdrant 原始结果列表，每项含：
              - chunk_id: str
              - score:    float  （余弦相似度 0-1）
              - payload:  dict   （含 doc_id / chunk_index / content_preview 等）
        """
        return qdrant_client.search_vectors(query_vector, top_k, doc_id_filter)

    def enrich(
        self,
        raw: list[dict[str, Any]],
        db: Session,
    ) -> list[RetrievedChunk]:
        """
        从 PostgreSQL 批量查询，将 content_preview 替换为完整 content。

        在主 async 上下文中调用（不在 to_thread 内），避免 SQLAlchemy Session
        跨线程使用的安全隐患。

        Fallback：若 chunk 不在 DB 中（理论上不会），降级使用 content_preview。

        source 字段优先级：
          metadata["filename"] > metadata["url"] > payload["source_type"]
        """
        if not raw:
            return []

        chunk_ids = [r["chunk_id"] for r in raw]
        db_map: dict[str, Chunk] = {
            c.id: c
            for c in db.query(Chunk).filter(Chunk.id.in_(chunk_ids)).all()
        }

        results: list[RetrievedChunk] = []
        for r in raw:
            cid = r["chunk_id"]
            payload = r.get("payload", {})
            chunk = db_map.get(cid)

            if chunk:
                content = chunk.content
                meta: dict[str, Any] = chunk.metadata_ or {}
            else:
                content = payload.get("content_preview", "")
                meta = {}

            source = (
                meta.get("filename")
                or meta.get("url")
                or payload.get("source_type")
                or None
            )

            results.append(
                RetrievedChunk(
                    chunk_id=cid,
                    doc_id=payload.get("doc_id", ""),
                    content=content,
                    score=r["score"],
                    source=source,
                    chunk_index=payload.get("chunk_index", 0),
                    metadata={**payload, **meta},
                )
            )

        return results
