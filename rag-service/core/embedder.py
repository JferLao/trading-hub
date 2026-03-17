"""
Phase 6 · Embedding 层

T6.1  BaseEmbedder      — 抽象接口：embed_one / embed_batch
T6.2  QwenEmbedder      — 通义千问 text-embedding-v3（多语言，1024 维）
T6.5  get_embedder()    — 工厂函数，按 config.embedding_provider 路由
T6.6  embed_and_index() — 批量 embed 子块 → 写 Qdrant
"""

from abc import ABC, abstractmethod
from typing import Any

from loguru import logger
from openai import OpenAI
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)
from sqlalchemy.orm import Session

from config import settings


# ── T6.1 BaseEmbedder ─────────────────────────────────────────────────────────

class BaseEmbedder(ABC):
    """Embedding 抽象接口，所有 Provider 实现此协议。"""

    @abstractmethod
    def embed_one(self, text: str) -> list[float]:
        """对单条文本计算 embedding 向量。"""

    @abstractmethod
    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """批量计算 embedding，返回顺序与输入一致。"""

    @property
    @abstractmethod
    def dim(self) -> int:
        """向量维度。"""


# ── T6.2 QwenEmbedder ─────────────────────────────────────────────────────────

class QwenEmbedder(BaseEmbedder):
    """
    通义千问 text-embedding-v3 Embedding。

    特性：
      - 多语言：支持中英日韩等 50+ 语言，适合混语言研报场景
      - 向量维度：1024
      - 接口：OpenAI 兼容协议，通过 DashScope compatible-mode 调用
      - 重试：tenacity 指数退避，最多 3 次，覆盖网络抖动和限速场景
    """

    _DIM = 1024

    def __init__(self) -> None:
        self._client = OpenAI(
            api_key=settings.qwen_api_key,
            base_url=settings.qwen_base_url,
        )
        self._model = settings.embedding_model  # text-embedding-v3
        logger.debug(
            f"[QwenEmbedder] model={self._model}  dim={self._DIM}  "
            f"base_url={settings.qwen_base_url}"
        )

    @property
    def dim(self) -> int:
        return self._DIM

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(Exception),
        reraise=True,
    )
    def _call_api(self, texts: list[str]) -> list[list[float]]:
        """
        调用 DashScope Embedding API，失败自动重试（指数退避）。
        resp.data 中每条按 index 字段排序，保证顺序与输入一致。
        """
        resp = self._client.embeddings.create(
            model=self._model,
            input=texts,
            dimensions=self._DIM,
        )
        # 按 index 排序，防止 API 乱序返回
        return [item.embedding for item in sorted(resp.data, key=lambda x: x.index)]

    def embed_one(self, text: str) -> list[float]:
        return self._call_api([text])[0]

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        return self._call_api(texts)


# ── T6.5 get_embedder ─────────────────────────────────────────────────────────

def get_embedder(provider: str | None = None) -> BaseEmbedder:
    """
    工厂函数：根据 provider 返回对应 Embedder 实例。
    默认读 config.embedding_provider（当前：qwen）。
    """
    p = (provider or settings.embedding_provider).lower()
    if p == "qwen":
        return QwenEmbedder()
    raise ValueError(
        f"不支持的 embedding provider: '{p}'。当前可用：qwen"
    )


# ── T6.6 embed_and_index ──────────────────────────────────────────────────────

def embed_and_index(
    doc_id: str,
    child_ids: list[str],
    db: Session,
    embedder: BaseEmbedder | None = None,
    batch_size: int = 10,
) -> None:
    """
    批量 Embed 子块并写入 Qdrant。

    仅处理 chunk_level="child" 的块（父块不进向量库）。
    按 batch_size 分批请求 Embedding API，减少单次超时风险。

    Args:
        doc_id:     所属文档 ID（用于日志溯源）
        child_ids:  save_hierarchical_chunks() 返回的 child chunk_id 列表
        db:         SQLAlchemy Session
        embedder:   Embedder 实例，None 时自动调用 get_embedder()
        batch_size: 每批最多文本数（Qwen text-embedding-v3 上限 = 10）
    """
    if not child_ids:
        logger.debug(f"[embed_and_index] doc_id={doc_id[:8]}... 无子块，跳过")
        return

    if embedder is None:
        embedder = get_embedder()

    from models.db import Chunk
    import storage.qdrant_client as qdrant_store

    # 一次性查出所有子块，构建 id → ORM 映射（避免 N+1 查询）
    rows = db.query(Chunk).filter(Chunk.id.in_(child_ids)).all()
    chunk_map: dict[str, Any] = {r.id: r for r in rows}

    total = 0
    for batch_start in range(0, len(child_ids), batch_size):
        batch_ids = child_ids[batch_start: batch_start + batch_size]
        batch_chunks = [chunk_map[cid] for cid in batch_ids if cid in chunk_map]
        if not batch_chunks:
            continue

        texts = [c.content for c in batch_chunks]
        vectors = embedder.embed_batch(texts)

        points = []
        for chunk, vector in zip(batch_chunks, vectors):
            meta = chunk.metadata_ or {}
            points.append({
                "id": chunk.id,
                "vector": vector,
                "payload": {
                    "doc_id": chunk.doc_id,
                    "chunk_index": chunk.chunk_index,
                    "chunk_level": chunk.chunk_level,
                    "content_preview": chunk.content[:200],
                    "source_type": meta.get("source_type", ""),
                },
            })

        qdrant_store.upsert_vectors(points)
        total += len(batch_chunks)
        logger.debug(
            f"[embed_and_index] batch {batch_start // batch_size + 1}: "
            f"{len(batch_chunks)} chunks → Qdrant"
        )

    logger.info(
        f"[embed_and_index] doc_id={doc_id[:8]}... "
        f"共写入 {total} 个子块向量到 Qdrant"
    )
