#!/usr/bin/env python3
"""
T0.3 初始化脚本：创建 Qdrant Collection、OpenSearch 索引、MinIO Bucket。

运行方式（在 rag-service 目录下）：
    python scripts/init_collections.py

依赖：先启动 Qdrant、OpenSearch、MinIO 服务，并配置好 .env。
"""

import sys
from pathlib import Path
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PayloadSchemaType

from opensearchpy import OpenSearch

# 保证能 import 到项目根目录的 config（无论从哪执行脚本）
ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config import settings


# ---------------------------------------------------------------------------
# T0.3a 创建 Qdrant Collection（向量维度 + 余弦距离）
# ---------------------------------------------------------------------------
def init_qdrant_collection():
    """创建 Qdrant 集合：向量维度与 config.embedding_dim 一致，距离用余弦相似度。"""
    kwargs = {"url": settings.qdrant_url, "check_compatibility": False}
    if getattr(settings, "qdrant_api_key", None):
        kwargs["api_key"] = settings.qdrant_api_key
    client = QdrantClient(**kwargs)
    name = settings.qdrant_collection
    dim = settings.embedding_dim

    # 若已存在可先删除再建（可选），或改用 get_collection 判断
    collections = [c.name for c in client.get_collections().collections]
    if name in collections:
        print(f"[Qdrant] Collection '{name}' 已存在，跳过创建")
        return

    client.create_collection(
        collection_name=name,
        vectors_config=VectorParams(
            size=dim,
            distance=Distance.COSINE,
        ),
    )
    print(f"[Qdrant] 已创建 Collection: {name}, dim={dim}, distance=COSINE")

    # 为 doc_id 建 payload 索引（filter 查询必须有索引）
    client.create_payload_index(
        collection_name=name,
        field_name="doc_id",
        field_schema=PayloadSchemaType.KEYWORD,
    )
    print(f"[Qdrant] 已为 doc_id 建 payload 索引")


# ---------------------------------------------------------------------------
# T0.3b 创建 OpenSearch 索引（mapping: content / doc_id / chunk_index）
# ---------------------------------------------------------------------------
def init_opensearch_index():
    """创建 OpenSearch 索引，用于 BM25 全文检索。"""

    client = OpenSearch(
        hosts=[settings.opensearch_url],
        http_auth=(settings.opensearch_user, settings.opensearch_password),
        use_ssl=settings.opensearch_url.startswith("https"),
        verify_certs=False,
    )
    index_name = settings.opensearch_index

    if client.indices.exists(index=index_name):
        print(f"[OpenSearch] 索引 '{index_name}' 已存在，跳过创建")
        return

    # mapping：与 TASKS 要求一致
    body = {
        "settings": {
            "number_of_shards": 1,
            "number_of_replicas": 0,
        },
        "mappings": {
            "properties": {
                # content：全文检索主字段
                # 安装 analysis-ik 插件后可改为 "analyzer": "ik_max_word"
                "content":     {"type": "text", "analyzer": "standard"},
                "doc_id":      {"type": "keyword"},
                "chunk_index": {"type": "integer"},
                "chunk_level": {"type": "keyword"},   # "parent" | "child"
                "parent_id":   {"type": "keyword"},   # 子块指向父块 UUID
                "metadata":    {"type": "object", "dynamic": True},
            }
        },
    }
    client.indices.create(index=index_name, body=body)
    print(
        f"[OpenSearch] 已创建索引: {index_name}, mapping: content / doc_id / chunk_index"
    )


# ---------------------------------------------------------------------------
# T0.3c 创建 MinIO Bucket
# ---------------------------------------------------------------------------
def init_minio_bucket():
    """创建 MinIO 存储桶，用于存放原始上传文件。"""
    from minio import Minio

    # MinIO 客户端要的是 host:port，不能带 http(s)://
    endpoint = settings.minio_endpoint.strip()
    for prefix in ("https://", "http://"):
        if endpoint.startswith(prefix):
            endpoint = endpoint[len(prefix) :]
            break
    secure = getattr(settings, "minio_secure", False)

    client = Minio(
        endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=secure,
    )
    bucket = settings.minio_bucket

    if client.bucket_exists(bucket):
        print(f"[MinIO] Bucket '{bucket}' 已存在，跳过创建")
        return

    client.make_bucket(bucket)
    print(f"[MinIO] 已创建 Bucket: {bucket}")


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------
def main():
    print("开始执行 T0.3 初始化...")
    print(f"  Qdrant: {settings.qdrant_url}  collection={settings.qdrant_collection}")
    print(f"  OpenSearch: {settings.opensearch_url}  index={settings.opensearch_index}")
    print(f"  MinIO: {settings.minio_endpoint}  bucket={settings.minio_bucket}")
    print()

    failed = []
    for name, fn in [
        ("Qdrant", init_qdrant_collection),
        ("OpenSearch", init_opensearch_index),
        ("MinIO", init_minio_bucket),
    ]:
        try:
            fn()
        except Exception as e:
            print(f"[{name}] 失败: {e}", file=sys.stderr)
            failed.append(name)

    if failed:
        print(f"\nT0.3 部分失败: {', '.join(failed)}。请确认对应服务已启动（如 OpenSearch 需本地运行或 Docker）。", file=sys.stderr)
        sys.exit(1)
    print("\nT0.3 初始化完成。")


if __name__ == "__main__":
    main()
