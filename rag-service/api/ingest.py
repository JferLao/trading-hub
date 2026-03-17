"""
Phase 3 · Ingestion API
T3.1  POST /ingest/file    — 文件上传（pdf/docx/doc/xlsx/xls/csv/pptx/ppt/txt/md/rtf/html）
T3.2  POST /ingest/url     — URL 摄入
T3.3  POST /ingest/text    — 纯文本摄入
T3.4  GET  /ingest/{doc_id}/status — 查询处理状态
T3.5  DELETE /ingest/{doc_id}      — 级联删除
"""

import json
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from loguru import logger
from sqlalchemy.orm import Session

from database import get_db
from models.db import Document
from models.schemas import IngestResponse, IngestTextRequest, IngestURLRequest
import storage.minio_client as minio_store
import storage.qdrant_client as qdrant_store
import storage.opensearch_client as opensearch_store
import storage.neo4j_client as neo4j_store
from core.pipeline import run_ingestion

router = APIRouter()

# 允许上传的文件扩展名 → Content-Type
ALLOWED_EXTENSIONS: dict[str, str] = {
    # 文档类
    ".pdf":  "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".doc":  "application/msword",
    ".rtf":  "application/rtf",
    # 表格类
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls":  "application/vnd.ms-excel",
    ".csv":  "text/csv",
    # 演示类
    ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    ".ppt":  "application/vnd.ms-powerpoint",
    # 纯文本类
    ".txt":  "text/plain",
    ".md":   "text/markdown",
    # 网页类
    ".html": "text/html",
    ".htm":  "text/html",
}


def _make_doc_id() -> str:
    return str(uuid.uuid4())


def _get_doc_or_404(doc_id: str, db: Session) -> Document:
    doc = db.get(Document, doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"文档 {doc_id} 不存在")
    return doc


# ── T3.1  POST /ingest/file ───────────────────────────────────────────────────

@router.post("/file", response_model=IngestResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_file(
    file: UploadFile = File(..., description="上传文件（pdf / docx / txt / html）"),
    metadata: str = Form(default="{}", description="JSON 字符串，可选扩展元数据"),
    db: Session = Depends(get_db),
):
    """
    上传本地文件：校验类型 → 存 MinIO → 写 Document(pending) → 返回 doc_id
    """
    filename = file.filename or ""
    suffix = ("." + filename.rsplit(".", 1)[-1].lower()) if "." in filename else ""
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件类型 '{suffix}'，允许：{list(ALLOWED_EXTENSIONS)}",
        )

    try:
        meta = json.loads(metadata)
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="metadata 必须是合法的 JSON 字符串")

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="上传文件不能为空")

    doc_id = _make_doc_id()
    minio_path = f"docs/{doc_id}{suffix}"

    try:
        minio_store.upload_file(file_bytes, minio_path, ALLOWED_EXTENSIONS[suffix])
    except Exception as e:
        logger.error(f"MinIO 上传失败: {e}")
        raise HTTPException(status_code=500, detail=f"文件存储失败: {e}")

    doc = Document(
        id=doc_id,
        source_type="file",
        filename=filename,
        minio_path=minio_path,
        status="pending",
        metadata_=meta,
    )
    db.add(doc)
    db.commit()

    logger.info(f"[ingest/file] doc_id={doc_id} filename={filename} size={len(file_bytes)}B")
    run_ingestion(doc_id, db)
    final_status = db.get(Document, doc_id).status
    return IngestResponse(doc_id=doc_id, status=final_status, message=f"文件 '{filename}' 处理完成")


# ── T3.2  POST /ingest/url ────────────────────────────────────────────────────

@router.post("/url", response_model=IngestResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_url(
    body: IngestURLRequest,
    db: Session = Depends(get_db),
):
    """
    提交 URL：写 Document(source_type=url, pending) → 返回 doc_id
    """
    doc_id = _make_doc_id()
    meta = {"url": body.url, **body.metadata}

    doc = Document(
        id=doc_id,
        source_type="url",
        filename=body.url,
        minio_path=None,
        status="pending",
        metadata_=meta,
    )
    db.add(doc)
    db.commit()

    logger.info(f"[ingest/url] doc_id={doc_id} url={body.url}")
    run_ingestion(doc_id, db)
    final_status = db.get(Document, doc_id).status
    return IngestResponse(doc_id=doc_id, status=final_status, message=f"URL 处理完成")


# ── T3.3  POST /ingest/text ───────────────────────────────────────────────────

@router.post("/text", response_model=IngestResponse, status_code=status.HTTP_202_ACCEPTED)
async def ingest_text(
    body: IngestTextRequest,
    db: Session = Depends(get_db),
):
    """
    提交纯文本：写 Document(source_type=text, pending) → 返回 doc_id
    纯文本内容直接存入 metadata，不占用 MinIO。
    """
    doc_id = _make_doc_id()
    meta = {
        **body.metadata,
        **({} if not body.title else {"title": body.title}),
        **({} if not body.source else {"source": body.source}),
        "content_length": len(body.content),
        "raw_content": body.content,
    }

    doc = Document(
        id=doc_id,
        source_type="text",
        filename=body.title or f"text-{doc_id[:8]}",
        minio_path=None,
        status="pending",
        metadata_=meta,
    )
    db.add(doc)
    db.commit()

    logger.info(f"[ingest/text] doc_id={doc_id} length={len(body.content)}")
    run_ingestion(doc_id, db)
    final_status = db.get(Document, doc_id).status
    return IngestResponse(
        doc_id=doc_id,
        status=final_status,
        message=f"文本处理完成（{len(body.content)} 字符）",
    )


# ── T3.4  GET /ingest/{doc_id}/status ────────────────────────────────────────

@router.get("/{doc_id}/status")
async def get_status(doc_id: str, db: Session = Depends(get_db)):
    """
    查询文档处理状态。前端轮询直到 status=indexed 或 failed。
    """
    doc = _get_doc_or_404(doc_id, db)
    return {
        "doc_id": doc.id,
        "status": doc.status,
        "source_type": doc.source_type,
        "filename": doc.filename,
        "error_msg": doc.error_msg,
        "created_at": doc.created_at,
        "updated_at": doc.updated_at,
    }


# ── T3.5  DELETE /ingest/{doc_id} ─────────────────────────────────────────────

@router.delete("/{doc_id}", status_code=status.HTTP_200_OK)
async def delete_document(doc_id: str, db: Session = Depends(get_db)):
    """
    级联删除：MinIO 原始文件 → Qdrant 向量 → OpenSearch 索引 → PostgreSQL 记录
    各步骤失败不中断，收集 warnings 后一并返回。
    """
    doc = _get_doc_or_404(doc_id, db)
    warnings: list[str] = []

    if doc.minio_path:
        try:
            minio_store.delete_file(doc.minio_path)
        except Exception as e:
            warnings.append(f"MinIO: {e}")
            logger.warning(f"[delete] MinIO 失败 doc_id={doc_id}: {e}")

    try:
        qdrant_store.delete_by_doc_id(doc_id)
    except Exception as e:
        warnings.append(f"Qdrant: {e}")
        logger.warning(f"[delete] Qdrant 失败 doc_id={doc_id}: {e}")

    try:
        opensearch_store.delete_by_doc_id(doc_id)
    except Exception as e:
        warnings.append(f"OpenSearch: {e}")
        logger.warning(f"[delete] OpenSearch 失败 doc_id={doc_id}: {e}")

    try:
        neo4j_store.delete_by_doc_id(doc_id)
    except Exception as e:
        warnings.append(f"Neo4j: {e}")
        logger.warning(f"[delete] Neo4j 失败 doc_id={doc_id}: {e}")

    db.delete(doc)
    db.commit()

    logger.info(f"[delete] doc_id={doc_id} 删除完成 warnings={warnings}")
    return {"doc_id": doc_id, "deleted": True, "warnings": warnings or None}
