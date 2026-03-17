"""
Phase 8 · 摄入流水线编排

T8.1  run_ingestion(doc_id, db)  — 串联 Phase 4~7 的完整处理链路
T8.2  各步骤异常捕获             — 任意步骤失败 → status=failed + error_msg
"""

from loguru import logger
from sqlalchemy.orm import Session

from models.db import Document
from core.parser import get_parser, clean_text
from core.splitter import (
    Splitter, HierarchicalSplitter,
    save_chunks, save_hierarchical_chunks,
)
from core.embedder import get_embedder, embed_and_index
from storage.opensearch_client import bm25_index_chunks
import storage.minio_client as minio_store


def _set_status(doc: Document, status: str, db: Session, error_msg: str = "") -> None:
    doc.status = status
    if error_msg:
        doc.error_msg = error_msg
    db.commit()


def run_ingestion(doc_id: str, db: Session) -> None:
    """
    同步摄入流水线：解析 → 分块 → Embedding → BM25 索引。

    分块策略由 doc.metadata_["chunking_strategy"] 控制：
      "hierarchical"  → HierarchicalSplitter（研报等复杂文档）
      其他 / 缺省     → Splitter（普通文档）

    Args:
        doc_id: documents.id
        db:     SQLAlchemy Session（调用方管理生命周期）
    """
    doc = db.get(Document, doc_id)
    if not doc:
        logger.error(f"[pipeline] doc_id={doc_id} 不存在，跳过")
        return

    logger.info(f"[pipeline] 开始处理 doc_id={doc_id[:8]}... source_type={doc.source_type}")
    _set_status(doc, "processing", db)

    try:
        # ── Step 1：获取原始内容 ──────────────────────────────
        raw = _fetch_raw(doc)

        # ── Step 2：解析为纯文本 ──────────────────────────────
        parser = get_parser(doc.source_type, doc.filename)
        text = clean_text(parser.parse(raw))
        if not text.strip():
            raise ValueError("解析结果为空，文档可能是扫描件或格式不支持")
        logger.debug(f"[pipeline] 解析完成，{len(text)} 字符")

        # ── Step 3：分块 → 写 PostgreSQL ──────────────────────
        # 传给 Splitter 的 metadata 去掉 raw_content（避免占用 token 预算）
        meta = {k: v for k, v in (doc.metadata_ or {}).items() if k != "raw_content"}
        meta["source_type"] = doc.source_type
        strategy = meta.get("chunking_strategy", "simple")

        if strategy == "hierarchical":
            splitter = HierarchicalSplitter()
            parents, children = splitter.split(text, metadata=meta)
            child_ids = save_hierarchical_chunks(doc_id, parents, children, db)
            logger.debug(f"[pipeline] 父子分块：{len(parents)} parent + {len(children)} child")
        else:
            splitter = Splitter()
            chunks = splitter.split(text, metadata=meta)
            child_ids = save_chunks(doc_id, chunks, db)
            logger.debug(f"[pipeline] 单层分块：{len(chunks)} chunks")

        if not child_ids:
            raise ValueError("分块结果为空")

        # ── Step 4：Embedding → 写 Qdrant ─────────────────────
        embedder = get_embedder()
        embed_and_index(doc_id, child_ids, db, embedder=embedder)

        # ── Step 5：写 OpenSearch BM25 索引 ───────────────────
        bm25_index_chunks(doc_id, child_ids, db)

        # ── Step 6：更新状态 indexed ───────────────────────────
        _set_status(doc, "indexed", db)
        logger.info(f"[pipeline] doc_id={doc_id[:8]}... 处理完成 → indexed")

        # ── Step 7：触发图谱抽取（异步，不阻塞主流程）────────
        try:
            from tasks.graph_tasks import extract_graph_for_doc
            extract_graph_for_doc.delay(doc_id)
            logger.info(f"[pipeline] doc_id={doc_id[:8]}... 图谱抽取任务已提交 Celery")
        except Exception as e:
            # Celery/Redis 不可用时只打 warning，不影响摄入结果
            logger.warning(f"[pipeline] 图谱任务提交失败（Celery 未启动？）: {e}")

    except Exception as e:
        msg = str(e)
        logger.error(f"[pipeline] doc_id={doc_id[:8]}... 处理失败: {msg}")
        _set_status(doc, "failed", db, error_msg=msg)


def _fetch_raw(doc: Document) -> bytes | str:
    """
    根据 source_type 获取原始内容：
      file → 从 MinIO 下载 bytes
      url  → 返回 URL 字符串（HTMLParser 内部负责抓取）
      text → 从 metadata_.raw_content 取纯文本
    """
    if doc.source_type == "file":
        if not doc.minio_path:
            raise ValueError("file 类型文档缺少 minio_path")
        return minio_store.download_file(doc.minio_path)

    if doc.source_type == "url":
        url = (doc.metadata_ or {}).get("url") or doc.filename
        if not url:
            raise ValueError("url 类型文档缺少 url 字段")
        return url

    if doc.source_type == "text":
        content = (doc.metadata_ or {}).get("raw_content", "")
        if not content:
            raise ValueError("text 类型文档缺少 raw_content")
        return content

    raise ValueError(f"未知 source_type: {doc.source_type}")
