#!/usr/bin/env python3
"""
查看三个存储中的当前内容
运行方式：python scripts/browse_storage.py
"""

import sys, json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import settings
from minio import Minio
from qdrant_client import QdrantClient
from opensearchpy import OpenSearch


def browse_minio():
    print("\n" + "═" * 55)
    print("  MinIO — 原始文件列表")
    print("  控制台地址: http://localhost:9101  (admin/minioadmin)")
    print("═" * 55)
    endpoint = settings.minio_endpoint.strip().lstrip("http://").lstrip("https://")
    client = Minio(endpoint, access_key=settings.minio_access_key,
                   secret_key=settings.minio_secret_key, secure=settings.minio_secure)
    objects = list(client.list_objects(settings.minio_bucket, recursive=True))
    if not objects:
        print("  （bucket 为空）")
    for obj in objects:
        size_kb = round(obj.size / 1024, 1) if obj.size else 0
        print(f"  📄 {obj.object_name}  [{size_kb} KB]  {obj.last_modified}")


def browse_opensearch():
    print("\n" + "═" * 55)
    print("  OpenSearch — 已索引分块")
    print("═" * 55)
    client = OpenSearch(
        hosts=[settings.opensearch_url],
        http_auth=(settings.opensearch_user, settings.opensearch_password),
        verify_certs=False, ssl_show_warn=False,
    )
    res = client.search(
        index=settings.opensearch_index,
        body={"query": {"match_all": {}}, "size": 20, "sort": [{"chunk_index": "asc"}]},
    )
    total = res["hits"]["total"]["value"]
    hits = res["hits"]["hits"]
    print(f"  共 {total} 个分块" + ("（显示前 20 条）" if total > 20 else ""))
    if not hits:
        print("  （索引为空）")
    for h in hits:
        src = h["_source"]
        content_preview = src.get("content", "")[:60].replace("\n", " ")
        print(f"  [{src.get('chunk_index'):>3}] doc={src.get('doc_id','')[:8]}...  {content_preview}...")


def browse_qdrant():
    print("\n" + "═" * 55)
    print("  Qdrant — 向量索引")
    print("═" * 55)
    kwargs = {"url": settings.qdrant_url, "check_compatibility": False}
    if settings.qdrant_api_key:
        kwargs["api_key"] = settings.qdrant_api_key
    client = QdrantClient(**kwargs)
    info = client.get_collection(settings.qdrant_collection)
    print(f"  Collection: {settings.qdrant_collection}")
    print(f"  向量数: {info.points_count}  状态: {info.status}")
    if info.points_count and info.points_count > 0:
        # 取前 10 条 payload 预览（不取向量，节省带宽）
        results = client.scroll(
            collection_name=settings.qdrant_collection,
            limit=10,
            with_payload=True,
            with_vectors=False,
        )
        for point in results[0]:
            p = point.payload or {}
            content_preview = str(p.get("content", ""))[:60].replace("\n", " ")
            print(f"  id={str(point.id)[:8]}...  doc={str(p.get('doc_id',''))[:8]}...  [{p.get('chunk_index')}]  {content_preview}...")
    else:
        print("  （collection 为空）")


def browse_postgres():
    print("\n" + "═" * 55)
    print("  PostgreSQL — 文档记录")
    print("═" * 55)
    from sqlalchemy import create_engine, text
    engine = create_engine(settings.database_url, pool_pre_ping=True)
    with engine.connect() as conn:
        docs = conn.execute(text(
            "SELECT id, source_type, filename, status, created_at FROM documents ORDER BY created_at DESC LIMIT 10"
        )).fetchall()
        chunks = conn.execute(text("SELECT COUNT(*) FROM chunks")).scalar()
        print(f"  文档数: {len(docs)}  分块数: {chunks}")
        if not docs:
            print("  （documents 表为空）")
        for d in docs:
            print(f"  [{d.status:>10}] {d.source_type:>4}  {(d.filename or '—')[:30]:<30}  {str(d.id)[:8]}...  {d.created_at}")


if __name__ == "__main__":
    browse_minio()
    browse_opensearch()
    browse_qdrant()
    browse_postgres()
    print()
