"""
T2.3 · OpenSearch 客户端封装
- index_chunk      单条 chunk 写入索引
- bulk_index       批量写入（推荐，减少网络往返）
- bm25_search      BM25 全文检索
- delete_by_doc_id 按文档 ID 批量删除索引文档
- index_health     索引状态检查
"""

from typing import Any

from opensearchpy import OpenSearch
from opensearchpy.helpers import bulk

from config import settings


def _build_client() -> OpenSearch:
    return OpenSearch(
        hosts=[settings.opensearch_url],
        http_auth=(settings.opensearch_user, settings.opensearch_password),
        use_ssl=settings.opensearch_url.startswith("https"),
        verify_certs=False,
        ssl_show_warn=False,
    )


# ── T0.4 连通性验证 ───────────────────────────────────────────────────────────

def health_check() -> dict[str, Any]:
    """验证 OpenSearch 集群连通性。"""
    try:
        client = _build_client()
        health = client.cluster.health()
        return {
            "status": "ok",
            "cluster_status": health.get("status"),
            "number_of_nodes": health.get("number_of_nodes"),
        }
    except Exception as e:
        return {"status": "error", "detail": str(e)}


def index_health() -> dict[str, Any]:
    """验证目标索引存在并返回文档数。"""
    try:
        client = _build_client()
        index = settings.opensearch_index
        if not client.indices.exists(index=index):
            return {"status": "error", "detail": f"索引 '{index}' 不存在"}
        stats = client.indices.stats(index=index)
        doc_count = stats["indices"][index]["total"]["docs"]["count"]
        return {"status": "ok", "index": index, "doc_count": doc_count}
    except Exception as e:
        return {"status": "error", "detail": str(e)}


# ── T2.3 增删查接口 ───────────────────────────────────────────────────────────

def index_chunk(chunk_id: str, content: str, doc_id: str, chunk_index: int, metadata: dict[str, Any] | None = None) -> None:
    """
    单条写入（适合少量场景或测试）。
    生产环境优先使用 bulk_index。
    """
    client = _build_client()
    client.index(
        index=settings.opensearch_index,
        id=chunk_id,
        body={
            "content": content,
            "doc_id": doc_id,
            "chunk_index": chunk_index,
            "metadata": metadata or {},
        },
    )


def bulk_index(chunks: list[dict[str, Any]]) -> tuple[int, list]:
    """
    批量写入，减少网络往返，适合摄入流水线。
    chunks 格式：
        [{"chunk_id": ..., "content": ..., "doc_id": ..., "chunk_index": ..., "metadata": {...}}, ...]
    返回 (成功数, 失败列表)。
    """
    client = _build_client()
    actions = [
        {
            "_index": settings.opensearch_index,
            "_id": c["chunk_id"],
            "_source": {
                "content":     c["content"],
                "doc_id":      c["doc_id"],
                "chunk_index": c["chunk_index"],
                "chunk_level": c.get("chunk_level", "child"),
                "parent_id":   c.get("parent_id"),
                "metadata":    c.get("metadata", {}),
            },
        }
        for c in chunks
    ]
    success, errors = bulk(client, actions, raise_on_error=False)
    return success, errors


def bm25_search(
    query: str,
    top_k: int = 10,
    doc_id_filter: str | None = None,
) -> list[dict[str, Any]]:
    """
    BM25 全文检索。
    doc_id_filter: 不为空时通过 filter 限定只在该文档内检索。
    返回列表，每项含 chunk_id / score / content / doc_id / chunk_index。
    """
    client = _build_client()

    must_clauses: list[dict] = [{"match": {"content": {"query": query}}}]
    filter_clauses: list[dict] = []

    if doc_id_filter:
        filter_clauses.append({"term": {"doc_id": doc_id_filter}})

    body: dict[str, Any] = {
        "query": {
            "bool": {
                "must": must_clauses,
                **({"filter": filter_clauses} if filter_clauses else {}),
            }
        },
        "size": top_k,
    }

    response = client.search(index=settings.opensearch_index, body=body)
    hits = response["hits"]["hits"]

    return [
        {
            "chunk_id": h["_id"],
            "score": h["_score"],
            "content": h["_source"].get("content", ""),
            "doc_id": h["_source"].get("doc_id", ""),
            "chunk_index": h["_source"].get("chunk_index", 0),
            "metadata": h["_source"].get("metadata", {}),
        }
        for h in hits
    ]


def delete_by_doc_id(doc_id: str) -> int:
    """
    按 doc_id 删除该文档下所有索引文档。
    返回实际删除的文档数。
    """
    client = _build_client()
    response = client.delete_by_query(
        index=settings.opensearch_index,
        body={"query": {"term": {"doc_id": doc_id}}},
    )
    return response.get("deleted", 0)


# ── T7.1 / T7.2  BM25 索引写入 ───────────────────────────────────────────────

def bm25_index_chunks(
    doc_id: str,
    child_ids: list[str],
    db: "Session",
) -> int:
    """
    T7.1：从 PostgreSQL 查出子块，批量写入 OpenSearch。
    只索引 chunk_level="child" 的块（父块不参与 BM25 检索）。

    Args:
        doc_id:    所属文档 ID（用于日志）
        child_ids: save_hierarchical_chunks() 返回的 child chunk_id 列表
        db:        SQLAlchemy Session

    Returns:
        成功写入的文档数
    """
    if not child_ids:
        return 0

    from models.db import Chunk

    rows = db.query(Chunk).filter(Chunk.id.in_(child_ids)).all()
    if not rows:
        return 0

    chunks = [
        {
            "chunk_id":    r.id,
            "content":     r.content,
            "doc_id":      r.doc_id,
            "chunk_index": r.chunk_index,
            "chunk_level": r.chunk_level,
            "parent_id":   r.parent_id,
            "metadata":    r.metadata_ or {},
        }
        for r in rows
    ]

    success, errors = bulk_index(chunks)
    if errors:
        from loguru import logger
        logger.warning(f"[bm25_index_chunks] doc_id={doc_id[:8]}... {len(errors)} 条写入失败")

    from loguru import logger
    logger.info(
        f"[bm25_index_chunks] doc_id={doc_id[:8]}... "
        f"写入 {success}/{len(chunks)} 条到 OpenSearch"
    )
    return success


def update_doc_bm25(
    doc_id: str,
    child_ids: list[str],
    db: "Session",
) -> int:
    """
    T7.2：文档更新时先删除旧索引，再重新写入。
    幂等操作：doc_id 不存在时删除步骤静默跳过。

    Returns:
        新写入的文档数
    """
    delete_by_doc_id(doc_id)
    return bm25_index_chunks(doc_id, child_ids, db)
