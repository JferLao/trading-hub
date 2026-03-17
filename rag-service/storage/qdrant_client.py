"""
T2.2 · Qdrant 客户端封装
- upsert_vectors    写入/更新向量（chunk 级别）
- search_vectors    向量相似度检索
- delete_by_doc_id  按文档 ID 批量删除向量
- collection_info   Collection 状态信息
"""

from typing import Any

from qdrant_client import QdrantClient as _QdrantClient
from qdrant_client.models import (
    PointStruct,
    Filter,
    FieldCondition,
    MatchValue,
    FilterSelector,
)

from config import settings


def _build_client() -> _QdrantClient:
    kwargs: dict[str, Any] = {
        "url": settings.qdrant_url,
        "check_compatibility": False,
    }
    if settings.qdrant_api_key:
        kwargs["api_key"] = settings.qdrant_api_key
    return _QdrantClient(**kwargs)


# ── T0.4 连通性验证 ───────────────────────────────────────────────────────────

def health_check() -> dict[str, Any]:
    """验证 Qdrant 连通性，列出所有 Collections。"""
    try:
        client = _build_client()
        collections = [c.name for c in client.get_collections().collections]
        return {"status": "ok", "collections": collections}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


def collection_info() -> dict[str, Any]:
    """返回目标 Collection 的 points 数和状态。"""
    try:
        client = _build_client()
        info = client.get_collection(settings.qdrant_collection)
        return {
            "status": "ok",
            "collection": settings.qdrant_collection,
            "points_count": info.points_count,
            "indexed_vectors_count": info.indexed_vectors_count,
            "state": str(info.status),
        }
    except Exception as e:
        return {"status": "error", "detail": str(e)}


# ── T2.2 增删查接口 ───────────────────────────────────────────────────────────

def upsert_vectors(points: list[dict[str, Any]]) -> None:
    """
    批量写入/更新向量。
    points 格式：[{"id": chunk_id, "vector": [...], "payload": {...}}, ...]
    payload 建议包含：doc_id / chunk_index / content（前 500 字）/ source
    upsert 语义：id 已存在则更新，不存在则插入，天然幂等。
    """
    client = _build_client()
    structs = [
        PointStruct(id=p["id"], vector=p["vector"], payload=p.get("payload", {}))
        for p in points
    ]
    client.upsert(collection_name=settings.qdrant_collection, points=structs)


def search_vectors(
    query_vector: list[float],
    top_k: int = 10,
    doc_id_filter: str | None = None,
) -> list[dict[str, Any]]:
    """
    向量相似度检索，返回 top_k 个最相关的 chunk。
    doc_id_filter: 不为空时只在该文档内检索。
    返回列表，每项含 chunk_id / score / payload。
    """
    client = _build_client()

    query_filter = None
    if doc_id_filter:
        query_filter = Filter(
            must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id_filter))]
        )

    # qdrant-client >= 1.14 使用 query_points 替代已废弃的 search
    response = client.query_points(
        collection_name=settings.qdrant_collection,
        query=query_vector,
        limit=top_k,
        query_filter=query_filter,
        with_payload=True,
    )

    return [
        {
            "chunk_id": str(p.id),
            "score": p.score,
            "payload": p.payload or {},
        }
        for p in response.points
    ]


def delete_by_doc_id(doc_id: str) -> None:
    """
    按 doc_id 删除该文档下所有向量点。
    DELETE /ingest/{doc_id} 时调用，与 PostgreSQL / OpenSearch 级联删除配套。
    """
    client = _build_client()
    client.delete(
        collection_name=settings.qdrant_collection,
        points_selector=FilterSelector(
            filter=Filter(
                must=[FieldCondition(key="doc_id", match=MatchValue(value=doc_id))]
            )
        ),
    )
