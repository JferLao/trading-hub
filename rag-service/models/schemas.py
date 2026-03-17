"""
T1.4 · Pydantic Schemas（请求 / 响应数据结构）
T1.4a  IngestFileRequest / IngestURLRequest / IngestTextRequest
T1.4b  IngestResponse
T1.4c  RetrieveRequest
T1.4d  RetrieveResponse / RetrievedChunk
T1.4e  ChatRequest
T1.4f  ChatResponse / ChatStreamChunk
T1.4g  EvalRequest / EvalResult
"""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field, HttpUrl


# ── T1.4a · Ingestion 请求 ───────────────────────────────────────────────────

class IngestFileRequest(BaseModel):
    """文件摄入请求（multipart/form-data，字段由 FastAPI UploadFile 处理，此处仅含可选字段）"""
    metadata: dict[str, Any] = Field(default_factory=dict, description="可选的扩展元数据")


class IngestURLRequest(BaseModel):
    """URL 摄入请求"""
    url: str = Field(..., description="要抓取并解析的网页 URL")
    metadata: dict[str, Any] = Field(default_factory=dict, description="可选的扩展元数据")


class IngestTextRequest(BaseModel):
    """纯文本摄入请求"""
    content: str = Field(..., min_length=1, description="纯文本内容")
    title: str | None = Field(None, description="可选标题，写入 metadata")
    source: str | None = Field(None, description="可选来源描述，写入 metadata")
    metadata: dict[str, Any] = Field(default_factory=dict, description="可选的扩展元数据")


# ── T1.4b · Ingestion 响应 ───────────────────────────────────────────────────

class IngestResponse(BaseModel):
    """摄入接口的统一响应"""
    doc_id: str = Field(..., description="文档唯一 ID")
    status: Literal["pending", "processing", "indexed", "failed"] = Field(
        ..., description="当前处理状态"
    )
    message: str = Field(..., description="描述性消息")


# ── T1.4c · Retrieve 请求 ────────────────────────────────────────────────────

class RetrieveRequest(BaseModel):
    """混合检索请求"""
    query: str = Field(..., min_length=1, description="检索 query 文本")
    top_k: int = Field(default=5, ge=1, le=50, description="返回的最终结果数")
    filters: dict[str, Any] | None = Field(
        None, description="过滤条件，如 {doc_id: '...'}  或 {source_type: 'file'}"
    )
    use_reranker: bool = Field(default=True, description="是否启用 Cross-Encoder 重排")
    use_graph: bool = Field(default=False, description="是否启用 GraphRAG 三路融合（T19.1）")
    graph_mode: Literal["local", "global", "auto"] = Field(
        default="auto", description="图检索模式：local（实体邻域）/ global（社区Map-Reduce）/ auto（自动）"
    )


# ── T1.4d · Retrieve 响应 ────────────────────────────────────────────────────

class RetrievedChunk(BaseModel):
    """单个检索结果块"""
    chunk_id: str = Field(..., description="分块 ID")
    doc_id: str = Field(..., description="所属文档 ID")
    content: str = Field(..., description="分块文本内容")
    score: float = Field(..., description="相关性分数（越高越相关）")
    source: str | None = Field(None, description="来源描述（文件名 / URL）")
    chunk_index: int = Field(..., description="块在文档中的序号")
    metadata: dict[str, Any] = Field(default_factory=dict)


class RetrieveResponse(BaseModel):
    """混合检索响应"""
    query: str
    chunks: list[RetrievedChunk]
    total: int = Field(..., description="返回的 chunk 总数")


# ── T1.4e · Chat 请求 ────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    """多轮对话历史中的单条消息"""
    role: Literal["user", "assistant", "system"]
    content: str


class ChatRequest(BaseModel):
    """RAG 问答请求"""
    query: str = Field(..., min_length=1, description="用户问题")
    top_k: int = Field(default=5, ge=1, le=20, description="检索后用于生成的 chunk 数")
    stream: bool = Field(default=False, description="是否使用流式输出（SSE）")
    history: list[ChatMessage] = Field(
        default_factory=list, description="多轮对话历史（按时间顺序）"
    )
    filters: dict[str, Any] | None = Field(None, description="检索过滤条件")
    use_reranker: bool = Field(default=True, description="是否启用重排")
    use_graph: bool = Field(default=False, description="是否启用 GraphRAG 三路融合（T19.1）")
    graph_mode: Literal["local", "global", "auto"] = Field(
        default="auto", description="图检索模式：local / global / auto"
    )


# ── T1.4f · Chat 响应 ────────────────────────────────────────────────────────

class SourceAttribution(BaseModel):
    """引用溯源信息"""
    chunk_id: str
    doc_id: str
    source: str | None
    chunk_index: int
    snippet: str = Field(..., description="进入 context 的原文片段（前 200 字）")


class ChatResponse(BaseModel):
    """非流式 RAG 问答响应"""
    answer: str = Field(..., description="LLM 生成的答案")
    sources: list[SourceAttribution] = Field(
        default_factory=list, description="生成答案所引用的 chunk 列表"
    )
    query: str


class ChatStreamChunk(BaseModel):
    """流式输出的单个 SSE 片段"""
    delta: str = Field(..., description="本次增量 token 文本")
    done: bool = Field(default=False, description="是否为最后一个片段")
    sources: list[SourceAttribution] | None = Field(
        None, description="仅在 done=True 时携带引用列表"
    )


# ── T1.4g · Eval 请求 / 响应 ─────────────────────────────────────────────────

class EvalRequest(BaseModel):
    """离线评测请求（单条）"""
    question: str = Field(..., description="评测问题")
    expected_answer: str = Field(..., description="参考答案")
    expected_chunk_ids: list[str] = Field(
        default_factory=list, description="期望命中的 chunk ID 列表"
    )


class EvalResult(BaseModel):
    """离线评测结果（单条）"""
    question: str
    # 检索指标
    recall_at_k: float = Field(..., description="Recall@K")
    precision_at_k: float = Field(..., description="Precision@K")
    mrr: float = Field(..., description="Mean Reciprocal Rank")
    ndcg_at_k: float = Field(..., description="NDCG@K")
    # 生成指标（LLM-as-Judge，0~1）
    faithfulness: float | None = None
    answer_relevance: float | None = None
    answer_correctness: float | None = None
    # 元信息
    retrieved_chunk_ids: list[str] = Field(default_factory=list)
    generated_answer: str | None = None
