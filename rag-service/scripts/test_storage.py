#!/usr/bin/env python3
"""
Phase 2 存储客户端集成测试
运行方式（在 rag-service 目录下）：
    python scripts/test_storage.py
"""

import sys, uuid, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import storage.minio_client as minio
import storage.qdrant_client as qdrant
import storage.opensearch_client as opensearch

PASS = "✅"
FAIL = "❌"
results: list[tuple[str, bool, str]] = []


def check(name: str, condition: bool, detail: str = ""):
    icon = PASS if condition else FAIL
    print(f"  {icon}  {name}" + (f"  ({detail})" if detail else ""))
    results.append((name, condition, detail))


def section(title: str):
    print(f"\n{'─'*50}")
    print(f"  {title}")
    print(f"{'─'*50}")


# ────────────────────────────────────────────────
# T2.1  MinIO
# ────────────────────────────────────────────────
section("T2.1  MinIO")

# 连通性
hc = minio.health_check()
check("health_check", hc["status"] == "ok", f"bucket={hc.get('bucket')} exists={hc.get('exists')}")

# 上传
test_content = b"This is a RAG test file.\nLine 2."
obj_name = f"test/{uuid.uuid4()}.txt"
try:
    path = minio.upload_file(test_content, obj_name, "text/plain")
    check("upload_file", path == obj_name, f"path={path}")
except Exception as e:
    check("upload_file", False, str(e))
    path = None

# 下载
if path:
    try:
        data = minio.download_file(path)
        check("download_file", data == test_content, f"{len(data)} bytes, content match")
    except Exception as e:
        check("download_file", False, str(e))

# 预签名 URL
if path:
    try:
        url = minio.get_presigned_url(path, expires_seconds=300)
        check("get_presigned_url", url.startswith("http"), f"url={url[:50]}...")
    except Exception as e:
        check("get_presigned_url", False, str(e))

# 删除（幂等）
if path:
    try:
        minio.delete_file(path)
        minio.delete_file(path)   # 再删一次，应不报错
        check("delete_file (idempotent)", True, "second delete also ok")
    except Exception as e:
        check("delete_file (idempotent)", False, str(e))

# ────────────────────────────────────────────────
# T2.2  Qdrant
# ────────────────────────────────────────────────
section("T2.2  Qdrant")

hc2 = qdrant.health_check()
check("health_check", hc2["status"] == "ok", f"collections={hc2.get('collections')}")

ci = qdrant.collection_info()
check("collection_info", ci["status"] == "ok",
      f"points={ci.get('points_count')} state={ci.get('state')}")

doc_id = str(uuid.uuid4())
chunk_ids = [str(uuid.uuid4()) for _ in range(3)]

# upsert
try:
    points = [
        {
            "id": cid,
            "vector": [round(0.1 * (i + 1), 2)] * 1536,
            "payload": {
                "doc_id": doc_id,
                "chunk_index": i,
                "content": f"这是第 {i} 个分块，内容关于量化交易策略。",
            },
        }
        for i, cid in enumerate(chunk_ids)
    ]
    qdrant.upsert_vectors(points)
    check("upsert_vectors", True, f"{len(points)} points written")
except Exception as e:
    check("upsert_vectors", False, str(e))

# search（无 filter）
try:
    results_all = qdrant.search_vectors([0.1] * 1536, top_k=2)
    check("search_vectors (no filter)", len(results_all) > 0,
          f"top score={results_all[0]['score']:.4f}")
except Exception as e:
    check("search_vectors (no filter)", False, str(e))

# search（doc_id filter）
try:
    results_filtered = qdrant.search_vectors([0.1] * 1536, top_k=5, doc_id_filter=doc_id)
    check("search_vectors (doc_id filter)", len(results_filtered) == 3,
          f"{len(results_filtered)} results within doc")
except Exception as e:
    check("search_vectors (doc_id filter)", False, str(e))

# delete
try:
    qdrant.delete_by_doc_id(doc_id)
    after = qdrant.search_vectors([0.1] * 1536, top_k=5, doc_id_filter=doc_id)
    check("delete_by_doc_id", len(after) == 0,
          f"0 results after delete (was 3)")
except Exception as e:
    check("delete_by_doc_id", False, str(e))

# ────────────────────────────────────────────────
# T2.3  OpenSearch
# ────────────────────────────────────────────────
section("T2.3  OpenSearch")

hc3 = opensearch.health_check()
check("health_check", hc3["status"] == "ok",
      f"cluster={hc3.get('cluster_status')} nodes={hc3.get('number_of_nodes')}")

ih = opensearch.index_health()
check("index_health", ih["status"] == "ok",
      f"index={ih.get('index')} docs={ih.get('doc_count')}")

doc_id2 = str(uuid.uuid4())
chunks = [
    {
        "chunk_id": str(uuid.uuid4()),
        "content": f"量化交易中的均线策略第 {i} 段：移动平均线交叉信号分析。",
        "doc_id": doc_id2,
        "chunk_index": i,
        "metadata": {"page": i + 1},
    }
    for i in range(5)
]

# bulk_index
try:
    ok, errors = opensearch.bulk_index(chunks)
    check("bulk_index", ok == len(chunks) and len(errors) == 0,
          f"{ok} ok, {len(errors)} errors")
except Exception as e:
    check("bulk_index", False, str(e))

# index_chunk（单条写入）
try:
    single_id = str(uuid.uuid4())
    opensearch.index_chunk(
        chunk_id=single_id,
        content="这是一条单独写入的测试分块，用于验证 index_chunk 方法。",
        doc_id=doc_id2,
        chunk_index=99,
    )
    check("index_chunk", True, f"chunk_id={single_id[:8]}...")
except Exception as e:
    check("index_chunk", False, str(e))

time.sleep(1)  # 等 OpenSearch 索引刷新

# bm25_search（全局）
try:
    hits = opensearch.bm25_search("均线策略", top_k=3)
    check("bm25_search (global)", len(hits) > 0,
          f"{len(hits)} hits, top score={hits[0]['score']:.4f}, content={hits[0]['content'][:20]}...")
except Exception as e:
    check("bm25_search (global)", False, str(e))

# bm25_search（doc_id filter）
try:
    hits_f = opensearch.bm25_search("移动平均线", top_k=10, doc_id_filter=doc_id2)
    check("bm25_search (doc_id filter)", len(hits_f) > 0,
          f"{len(hits_f)} hits within doc")
except Exception as e:
    check("bm25_search (doc_id filter)", False, str(e))

# delete
try:
    deleted = opensearch.delete_by_doc_id(doc_id2)
    check("delete_by_doc_id", deleted >= len(chunks),
          f"{deleted} docs deleted")
except Exception as e:
    check("delete_by_doc_id", False, str(e))

# ────────────────────────────────────────────────
# 汇总
# ────────────────────────────────────────────────
print(f"\n{'═'*50}")
passed = sum(1 for _, ok, _ in results if ok)
total = len(results)
print(f"  测试结果：{passed} / {total} 通过")
if passed == total:
    print(f"  {PASS} 所有测试通过！")
else:
    print(f"  {FAIL} 以下测试失败：")
    for name, ok, detail in results:
        if not ok:
            print(f"     - {name}: {detail}")
print(f"{'═'*50}\n")
sys.exit(0 if passed == total else 1)
