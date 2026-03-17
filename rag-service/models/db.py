"""
T1.1 & T1.2 · SQLAlchemy ORM 模型
- Document：原始文档记录（来源、状态、MinIO 路径）
- Chunk：分块记录（内容、位置、token 数）
"""

import uuid
from datetime import datetime, timezone
from sqlalchemy import (
    Column, String, Integer, Text, DateTime,
    ForeignKey, Enum as SAEnum, Index
)
from sqlalchemy.orm import relationship
from sqlalchemy.dialects.postgresql import JSONB


# ── T14.6 EvaluationRun ───────────────────────────────────────────────────────

from database import Base


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _uuid() -> str:
    return str(uuid.uuid4())


# ── T1.1 Document ────────────────────────────────────────────────────────────

class Document(Base):
    """原始文档记录表。一条记录对应一个上传的文件 / URL / 纯文本。"""

    __tablename__ = "documents"

    id = Column(String(36), primary_key=True, default=_uuid, comment="文档唯一 ID（UUID）")
    source_type = Column(
        SAEnum("file", "url", "text", name="source_type_enum"),
        nullable=False,
        comment="来源类型",
    )
    filename = Column(String(512), nullable=True, comment="原始文件名（URL/text 场景为 None）")
    minio_path = Column(String(1024), nullable=True, comment="MinIO 对象路径（text 场景为 None）")
    status = Column(
        SAEnum("pending", "processing", "indexed", "failed", name="doc_status_enum"),
        nullable=False,
        default="pending",
        comment="处理状态",
    )
    error_msg = Column(Text, nullable=True, comment="失败时的错误信息")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=_now, onupdate=_now
    )
    graph_status = Column(
        String(20), nullable=False, server_default="pending",
        comment="图谱构建状态：pending / processing / done / failed",
    )
    metadata_ = Column(
        "metadata", JSONB, nullable=True, default=dict,
        comment="扩展元数据（标题、标签、自定义字段等）",
    )

    chunks = relationship("Chunk", back_populates="document", cascade="all, delete-orphan")

    def __repr__(self) -> str:
        return f"<Document id={self.id} source_type={self.source_type} status={self.status}>"


# ── T1.2 Chunk ───────────────────────────────────────────────────────────────

class Chunk(Base):
    """文本分块记录表。每个 Document 拆分后产生若干 Chunk。"""

    __tablename__ = "chunks"

    id = Column(String(36), primary_key=True, default=_uuid, comment="分块唯一 ID（UUID，同时作为 Qdrant point_id）")
    doc_id = Column(
        String(36), ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False, index=True, comment="所属文档 ID"
    )
    content = Column(Text, nullable=False, comment="分块文本内容")
    chunk_index = Column(Integer, nullable=False, comment="块在文档中的顺序（0-based）")
    char_start = Column(Integer, nullable=True, comment="在原文中的起始字符位置")
    char_end = Column(Integer, nullable=True, comment="在原文中的结束字符位置")
    token_count = Column(Integer, nullable=True, comment="tiktoken token 数")
    chunk_level = Column(
        String(10), nullable=False, server_default="child",
        comment="分层级别：parent（父块，仅存 PG）| child（子块，进向量库）",
    )
    parent_id = Column(
        String(36), ForeignKey("chunks.id", ondelete="SET NULL"),
        nullable=True, index=True,
        comment="父块 ID（chunk_level=child 时指向对应 parent 块）",
    )
    metadata_ = Column(
        "metadata", JSONB, nullable=True, default=dict,
        comment="扩展元数据（标题层级、页码等）",
    )

    document = relationship("Document", back_populates="chunks")

    def __repr__(self) -> str:
        return f"<Chunk id={self.id} doc_id={self.doc_id} index={self.chunk_index}>"


# ── T14.6 · EvaluationRun ────────────────────────────────────────────────────

class EvaluationRun(Base):
    """评测运行记录表。每次执行 run_eval.py 写入一条记录。"""

    __tablename__ = "evaluation_runs"

    id = Column(String(36), primary_key=True, default=_uuid, comment="运行唯一 ID（UUID）")
    dataset_name = Column(String(256), nullable=False, comment="评测集文件名")
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    metrics_json = Column(
        JSONB, nullable=False,
        comment="汇总指标（recall_at_k / precision_at_k / mrr / ndcg_at_k / faithfulness / answer_relevance / answer_correctness）",
    )
    results_json = Column(
        JSONB, nullable=True,
        comment="每道题的详细结果列表",
    )

    def __repr__(self) -> str:
        return f"<EvaluationRun id={self.id} dataset={self.dataset_name} at={self.created_at}>"
