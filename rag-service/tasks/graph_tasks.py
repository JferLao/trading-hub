"""
T16.3 · Celery 异步任务：文档图谱抽取

extract_graph_for_doc(doc_id)：
  - 查询文档下所有 child chunk
  - 按 GRAPH_EXTRACT_BATCH_SIZE 分批，批内用 ThreadPoolExecutor 并发调 LLM
  - 每批完成后立即写入 Neo4j（避免内存积压）
  - 全程更新 Document.graph_status（processing → done / failed）
  - 失败时自动重试（最多 3 次，间隔 60s）

并发度由 GRAPH_LLM_CONCURRENCY 控制（默认 5），
可根据 LLM 提供商的限速策略调整：
  - Qwen/OpenAI 免费层：建议 3~5
  - 付费 tier：可适当提高到 10

运行 Celery worker（在 rag-service 目录下）：
    celery -A celery_app worker --loglevel=info -Q graph -c 2
"""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor, as_completed

from loguru import logger

from celery_app import celery_app
from config import settings
from database import SessionLocal
from models.db import Document, Chunk
from core.graph.extractor import extract_entities_and_relations
import storage.neo4j_client as neo4j_store


# ── 工具函数 ──────────────────────────────────────────────────────────────────

def _set_graph_status(
    doc_id: str,
    status: str,
    db,
    error_msg: str = "",
) -> None:
    """更新 Document.graph_status，单独 commit 保证可见性。"""
    doc = db.get(Document, doc_id)
    if doc:
        doc.graph_status = status
        if error_msg:
            doc.error_msg = (doc.error_msg or "") + f" [graph:{error_msg[:200]}]"
        db.commit()


# ── Celery Task ───────────────────────────────────────────────────────────────

@celery_app.task(
    bind=True,
    name="tasks.graph_tasks.extract_graph_for_doc",
    queue="graph",
    max_retries=3,
    default_retry_delay=60,
)
def extract_graph_for_doc(self, doc_id: str) -> dict:
    """
    对指定文档的所有 child chunk 批量抽取实体和关系，写入 Neo4j。

    Args:
        doc_id: documents.id

    Returns:
        {"status": "done", "entities": N, "relations": M, "chunks": K}
    """
    db = SessionLocal()
    try:
        doc = db.get(Document, doc_id)
        if not doc:
            logger.warning(f"[graph_task] doc_id={doc_id} 不存在，跳过")
            return {"status": "skipped", "reason": "document not found"}

        if doc.status != "indexed":
            logger.warning(
                f"[graph_task] doc_id={doc_id[:8]} status={doc.status}，"
                "仅对 indexed 文档执行图谱抽取"
            )
            return {"status": "skipped", "reason": f"doc status={doc.status}"}

        _set_graph_status(doc_id, "processing", db)
        logger.info(f"[graph_task] 开始抽取 doc_id={doc_id[:8]}...")

        # 只处理 child 块（parent 块是 child 的聚合，内容重复）
        chunks: list[Chunk] = (
            db.query(Chunk)
            .filter(Chunk.doc_id == doc_id, Chunk.chunk_level == "child")
            .order_by(Chunk.chunk_index)
            .all()
        )

        if not chunks:
            logger.info(f"[graph_task] doc_id={doc_id[:8]} 无 chunk，跳过")
            _set_graph_status(doc_id, "done", db)
            return {"status": "done", "chunks": 0, "entities": 0, "relations": 0}

        batch_size = settings.graph_extract_batch_size
        concurrency = settings.graph_llm_concurrency
        total_entities = 0
        total_relations = 0

        for batch_start in range(0, len(chunks), batch_size):
            batch = chunks[batch_start: batch_start + batch_size]
            entity_params: list[dict] = []
            relation_params: list[dict] = []
            t0 = time.perf_counter()

            # 并发调 LLM：batch 内所有 chunk 同时发起请求
            with ThreadPoolExecutor(max_workers=concurrency) as executor:
                future_to_chunk = {
                    executor.submit(extract_entities_and_relations, chunk.content): chunk
                    for chunk in batch
                }
                for future in as_completed(future_to_chunk):
                    chunk = future_to_chunk[future]
                    try:
                        entities, relations = future.result()
                    except Exception as e:
                        logger.warning(f"[graph_task] chunk={chunk.id[:8]} 抽取异常，跳过: {e}")
                        continue

                    for e in entities:
                        entity_params.append({
                            "name":        e.name,
                            "type":        e.type,
                            "description": e.description,
                            "doc_id":      doc_id,
                            "chunk_id":    chunk.id,
                        })

                    for r in relations:
                        relation_params.append({
                            "source":   r.source,
                            "relation": r.relation,
                            "target":   r.target,
                            "chunk_id": chunk.id,
                            "weight":   r.weight,
                        })

            elapsed = time.perf_counter() - t0

            # 批量写 Neo4j（先写实体，再写关系——关系依赖实体节点存在）
            if entity_params:
                neo4j_store.upsert_entities_batch(entity_params)
            if relation_params:
                neo4j_store.upsert_relations_batch(relation_params)

            total_entities += len(entity_params)
            total_relations += len(relation_params)
            logger.debug(
                f"[graph_task] doc={doc_id[:8]} "
                f"batch {batch_start // batch_size + 1}/{-(-len(chunks) // batch_size)}: "
                f"{len(batch)} chunks 并发({concurrency}) 耗时 {elapsed:.1f}s | "
                f"{len(entity_params)} 实体, {len(relation_params)} 关系 → Neo4j"
            )

        _set_graph_status(doc_id, "done", db)
        logger.info(
            f"[graph_task] doc_id={doc_id[:8]} 完成: "
            f"{total_entities} 实体, {total_relations} 关系, {len(chunks)} chunks"
        )
        return {
            "status":    "done",
            "chunks":    len(chunks),
            "entities":  total_entities,
            "relations": total_relations,
        }

    except Exception as exc:
        msg = str(exc)
        logger.error(f"[graph_task] doc_id={doc_id[:8]} 失败: {msg}")
        _set_graph_status(doc_id, "failed", db, msg)
        raise self.retry(exc=exc)

    finally:
        db.close()
