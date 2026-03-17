"""
T5.1-T5.3 · 分块层

T5.1  Splitter 类          — 封装 LlamaIndex SentenceSplitter，tiktoken 计量 token
T5.2  ChunkData dataclass  — 携带 chunk_index / char_start / char_end / token_count
T5.3  save_chunks()        — 批量写入 PostgreSQL chunks 表

分块策略（三级降级）：
  段落边界（\\n\\n）→ 句子边界（.!?。！？）→ 字符截断
Token 计量编码：cl100k_base（与 text-embedding-3-small / GPT-4 一致）
"""

import re
import uuid
from dataclasses import dataclass, field
from typing import Any

import tiktoken
from loguru import logger
from sqlalchemy.orm import Session

from config import settings
from models.db import Chunk


# ── 纯正则句子分割器（绕过 NLTK，无需下载语料库）─────────────────────────────────

# 匹配英文句末（.!? 后跟空格+大写字母）和中文句末（。！？），以及段落分隔
_SENT_BOUNDARY = re.compile(
    r"(?<=[.!?])\s+(?=[A-Z\u4e00-\u9fff])"   # 英文句末
    r"|(?<=[。！？])\s*"                         # 中文句末
    r"|\n{2,}"                                  # 段落分隔（最高优先级由框架处理）
)


def _regex_sentence_splitter(text: str) -> list[str]:
    """
    纯正则句子分割，作为 LlamaIndex chunking_tokenizer_fn 注入。
    替代默认的 NLTK punkt 分词器，无需任何网络下载。
    支持中英文混合文本。
    """
    parts = _SENT_BOUNDARY.split(text)
    return [p.strip() for p in parts if p.strip()]


_ANCHOR_SENT_END = re.compile(r"[.!?。！？]")


def _recompute_offsets(
    original: str,
    chunk_texts: list[str],
    overlap_tokens: int,
) -> list[tuple[int, int]]:
    """
    为每个 chunk 在原始文本中定位 char_start / char_end。

    LlamaIndex 使用自定义 chunking_tokenizer_fn 时不会设置
    start_char_idx / end_char_idx（均返回 None），需要手动重建。

    策略：
      - 取每个 chunk 的「第一个完整句子」作为锚点（截至首个句末标点）
        避免锚点跨越 LlamaIndex 从 node.text 中裁剪掉的 \\n 字符而导致 find() 失败
      - 每次找到后，将 search_from 推进「当前 chunk 长度 - overlap 估算量」
        以确保下一个 chunk 的搜索窗口正确覆盖重叠区域
    """
    offsets: list[tuple[int, int]] = []
    # 粗估 overlap 字符数（英文约 4 chars/token，中文约 1.5 chars/token，取保守值 3）
    overlap_chars = max(0, overlap_tokens * 3)
    search_from = 0

    for chunk_text in chunk_texts:
        content = chunk_text.strip()
        if not content:
            offsets.append((search_from, search_from))
            continue

        # 用「第一个完整句子」做锚点：截至首个句末标点，最长 60 字符
        # 这样锚点不会跨越原始文本中的 \n，避免 find() 失败
        m = _ANCHOR_SENT_END.search(content[:60])
        anchor = content[: m.end()] if m else content[:20]

        pos = original.find(anchor, search_from)
        if pos == -1:
            pos = original.find(anchor, 0)   # 兜底：从头搜
        if pos == -1:
            pos = search_from                # 找不到时使用估算位置

        start = pos
        end = min(start + len(content), len(original))
        offsets.append((start, end))

        # 推进 search_from：跳过本 chunk 内容扣除 overlap 的部分
        advance = max(1, len(content) - overlap_chars)
        search_from = start + advance

    return offsets


# ── tiktoken 编码器（模块级缓存，首次调用约 80ms，之后从内存取）─────────────────

_ENCODING_NAME = "cl100k_base"
_encoder: tiktoken.Encoding | None = None


def _get_encoder() -> tiktoken.Encoding:
    global _encoder
    if _encoder is None:
        _encoder = tiktoken.get_encoding(_ENCODING_NAME)
    return _encoder


def count_tokens(text: str) -> int:
    """用 tiktoken cl100k_base 精确计算 token 数。"""
    return len(_get_encoder().encode(text))


# ── T5.2 ChunkData ────────────────────────────────────────────────────────────

@dataclass
class ChunkData:
    """
    单个分块的完整数据，作为 Splitter → save_chunks 之间的传输对象。
    与 ORM Chunk 模型解耦，不引入 SQLAlchemy 依赖。
    """
    content: str
    chunk_index: int
    char_start: int           # 在原始 clean_text 中的起始字符偏移
    char_end: int             # 在原始 clean_text 中的结束字符偏移
    token_count: int          # tiktoken cl100k_base 精确计数
    metadata: dict[str, Any] = field(default_factory=dict)
    chunk_level: str = "child"          # "parent" | "child"
    parent_chunk_index: int | None = None  # 子块专用：对应父块的 chunk_index


# ── T5.1 Splitter ─────────────────────────────────────────────────────────────

class Splitter:
    """
    文本分块器。

    封装 LlamaIndex SentenceSplitter，对外只暴露一个 split() 方法。
    参数从 config 读取，tiktoken 作为统一 tokenizer，确保 chunk_size
    的含义与 Embedding / LLM 的 token 计算一致。

    设计原则：
      - 段落优先：\n\n 是最强分割信号，不会跨段落合并
      - 句子完整：不在句子中间截断（除非单句超过 chunk_size）
      - 滑动窗口：chunk_overlap 让相邻块共享上下文，避免关键信息落在边界
    """

    def __init__(
        self,
        chunk_size: int | None = None,
        chunk_overlap: int | None = None,
    ):
        """
        Args:
            chunk_size:    目标块大小（token 数），默认读 config.chunk_size
            chunk_overlap: 相邻块重叠（token 数），默认读 config.chunk_overlap
        """
        from llama_index.core.node_parser import SentenceSplitter

        self.chunk_size = chunk_size or settings.chunk_size
        self.chunk_overlap = chunk_overlap or settings.chunk_overlap

        enc = _get_encoder()
        self._splitter = SentenceSplitter(
            chunk_size=self.chunk_size,
            chunk_overlap=self.chunk_overlap,
            tokenizer=enc.encode,                      # tiktoken token 计量
            chunking_tokenizer_fn=_regex_sentence_splitter,  # 纯正则，绕过 NLTK
        )
        logger.debug(
            f"[Splitter] 初始化 chunk_size={self.chunk_size} "
            f"chunk_overlap={self.chunk_overlap} encoding={_ENCODING_NAME}"
        )

    def split(self, text: str, metadata: dict[str, Any] | None = None) -> list[ChunkData]:
        """
        将文本切分为 ChunkData 列表。

        Args:
            text:     经 clean_text() 处理后的纯文本
            metadata: 文档级元数据，透传到每个 chunk（如文件名、来源 URL）

        Returns:
            按 chunk_index 升序排列的 ChunkData 列表。
            空文本或纯空白文本返回 []。
        """
        if not text or not text.strip():
            logger.debug("[Splitter] 空文本，跳过分块")
            return []

        from llama_index.core import Document as LlamaDocument

        doc_meta = dict(metadata) if metadata else {}
        nodes = self._splitter.get_nodes_from_documents(
            [LlamaDocument(text=text, metadata=doc_meta)]
        )

        # 提取有效 node 文本
        node_texts = [n.text for n in nodes if (n.text or "").strip()]

        # LlamaIndex 使用自定义 chunking_tokenizer_fn 时 char offset 为 None，
        # 调用 _recompute_offsets 在原始文本中重新定位每个 chunk 的位置
        offsets = _recompute_offsets(text, node_texts, self.chunk_overlap)

        chunks: list[ChunkData] = []
        for i, (content, (char_start, char_end)) in enumerate(zip(node_texts, offsets)):
            if not content.strip():
                continue
            chunks.append(ChunkData(
                content=content,
                chunk_index=i,
                char_start=char_start,
                char_end=char_end,
                token_count=count_tokens(content),
                metadata=dict(doc_meta),
            ))

        if chunks:
            token_counts = [c.token_count for c in chunks]
            logger.debug(
                f"[Splitter] {len(text)} chars → {len(chunks)} chunks | "
                f"token min/avg/max = "
                f"{min(token_counts)}/"
                f"{sum(token_counts) // len(token_counts)}/"
                f"{max(token_counts)}"
            )
        return chunks


# ── T5.3 save_chunks ──────────────────────────────────────────────────────────

def save_chunks(doc_id: str, chunks: list[ChunkData], db: Session) -> list[str]:
    """
    批量将 ChunkData 写入 PostgreSQL chunks 表。

    使用 add_all() + 单次 commit，减少 round-trip。
    chunk_id 采用新生成的 UUID，同一个 UUID 后续作为 Qdrant point_id
    和 OpenSearch 文档 _id，实现跨存储关联。

    Args:
        doc_id: 所属文档 ID（documents.id）
        chunks: Splitter.split() 返回的列表
        db:     SQLAlchemy Session（调用方管理生命周期）

    Returns:
        chunk_id 列表（顺序与 chunks 一致）
    """
    if not chunks:
        logger.debug(f"[save_chunks] doc_id={doc_id} 无 chunk，跳过写库")
        return []

    chunk_ids: list[str] = []
    orm_objects: list[Chunk] = []

    for c in chunks:
        chunk_id = str(uuid.uuid4())
        orm_objects.append(Chunk(
            id=chunk_id,
            doc_id=doc_id,
            content=c.content,
            chunk_index=c.chunk_index,
            char_start=c.char_start,
            char_end=c.char_end,
            token_count=c.token_count,
            chunk_level=c.chunk_level,
            metadata_=c.metadata,
        ))
        chunk_ids.append(chunk_id)

    db.add_all(orm_objects)
    db.commit()

    total_tokens = sum(c.token_count for c in chunks)
    logger.info(
        f"[save_chunks] doc_id={doc_id[:8]}... "
        f"写入 {len(chunk_ids)} chunks，共 {total_tokens} tokens"
    )
    return chunk_ids


# ── HierarchicalSplitter ───────────────────────────────────────────────────

class HierarchicalSplitter:
    """
    父子两级分块器（Small-to-Big）。

    父块（parent）：chunk_size 较大，保语义完整，只存 PostgreSQL，
                   作为 LLM 的上下文窗口。
    子块（child） ：chunk_size 较小，用于向量检索，同时写入
                   Qdrant / OpenSearch，通过 parent_id 关联父块。

    适合研报、长文档等需要「精准检索 + 完整上下文」的场景。
    """

    def __init__(
        self,
        parent_chunk_size: int | None = None,
        child_chunk_size: int | None = None,
        child_chunk_overlap: int | None = None,
    ):
        self._parent_splitter = Splitter(
            chunk_size=parent_chunk_size or settings.parent_chunk_size,
            chunk_overlap=0,  # 父块间不重叠
        )
        self._child_splitter = Splitter(
            chunk_size=child_chunk_size or settings.child_chunk_size,
            chunk_overlap=child_chunk_overlap or settings.child_chunk_overlap,
        )
        logger.debug(
            f"[HierarchicalSplitter] parent_chunk_size={self._parent_splitter.chunk_size} "
            f"child_chunk_size={self._child_splitter.chunk_size} "
            f"child_overlap={self._child_splitter.chunk_overlap}"
        )

    def split(
        self,
        text: str,
        metadata: dict[str, Any] | None = None,
    ) -> tuple[list[ChunkData], list[ChunkData]]:
        """
        将文本切分为父子两级 ChunkData 列表。

        Returns:
            (parent_chunks, child_chunks)
            - parent_chunks：chunk_level="parent"，不进向量库
            - child_chunks ：chunk_level="child"，parent_chunk_index 指向所属父块
        """
        parent_chunks = self._parent_splitter.split(text, metadata)
        for p in parent_chunks:
            p.chunk_level = "parent"

        child_chunks: list[ChunkData] = []
        global_idx = 0
        for p in parent_chunks:
            children = self._child_splitter.split(p.content, metadata)
            for c in children:
                c.chunk_level = "child"
                c.parent_chunk_index = p.chunk_index
                c.chunk_index = global_idx
                global_idx += 1
            child_chunks.extend(children)

        logger.debug(
            f"[HierarchicalSplitter] {len(parent_chunks)} parent chunks → "
            f"{len(child_chunks)} child chunks"
        )
        return parent_chunks, child_chunks


# ── save_hierarchical_chunks ───────────────────────────────────────────────

def save_hierarchical_chunks(
    doc_id: str,
    parent_chunks: list[ChunkData],
    child_chunks: list[ChunkData],
    db: Session,
) -> list[str]:
    """
    批量写入父子两级 ChunkData 到 PostgreSQL。

    步骤：
      1. flush 父块（chunk_level="parent"），获取其 UUID
      2. 以父块 UUID 填充子块的 parent_id，再 commit 子块

    Returns:
        child chunk_id 列表（顺序与 child_chunks 一致），
        用于后续写入 Qdrant / OpenSearch 的向量索引。
    """
    if not parent_chunks:
        logger.debug(f"[save_hierarchical_chunks] doc_id={doc_id} 无 parent chunk，跳过")
        return []

    # ── Step 1：写父块（flush，不 commit）─────────────────
    parent_id_map: dict[int, str] = {}
    parent_orm: list[Chunk] = []
    for p in parent_chunks:
        pid = str(uuid.uuid4())
        parent_id_map[p.chunk_index] = pid
        parent_orm.append(Chunk(
            id=pid,
            doc_id=doc_id,
            content=p.content,
            chunk_index=p.chunk_index,
            char_start=p.char_start,
            char_end=p.char_end,
            token_count=p.token_count,
            chunk_level="parent",
            parent_id=None,
            metadata_=p.metadata,
        ))
    db.add_all(parent_orm)
    db.flush()  # 让父块 ID 落库，子块 FK 可引用

    # ── Step 2：写子块（引用父块 UUID，一次 commit）────────
    child_ids: list[str] = []
    child_orm: list[Chunk] = []
    for c in child_chunks:
        cid = str(uuid.uuid4())
        child_orm.append(Chunk(
            id=cid,
            doc_id=doc_id,
            content=c.content,
            chunk_index=c.chunk_index,
            char_start=c.char_start,
            char_end=c.char_end,
            token_count=c.token_count,
            chunk_level="child",
            parent_id=parent_id_map.get(c.parent_chunk_index),
            metadata_=c.metadata,
        ))
        child_ids.append(cid)
    db.add_all(child_orm)
    db.commit()

    total_tokens = sum(c.token_count for c in child_chunks)
    logger.info(
        f"[save_hierarchical_chunks] doc_id={doc_id[:8]}... "
        f"{len(parent_chunks)} parent + {len(child_chunks)} child chunks，"
        f"共 {total_tokens} tokens（子块）"
    )
    return child_ids
