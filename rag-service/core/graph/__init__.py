"""
T18.6 · GraphRetriever 统一入口

支持三种模式：
  local  — Local Query：识别查询实体 → 邻域子图召回 → 返回图上下文 + 原始 chunk
  global — Global Query：embed 查询 → 社区相似度召回 → Map-Reduce → 返回综合回答
  auto   — 自动选择：含"总结/概述/整体"等关键词 → global，否则 → local
"""

from __future__ import annotations

from loguru import logger
from sqlalchemy.orm import Session

from models.schemas import RetrievedChunk
from core.graph.local_retriever import LocalRetriever
from core.graph.global_retriever import GlobalRetriever


# 触发 Global Query 的关键词（中英文）
_GLOBAL_KEYWORDS = frozenset({
    "总结", "概述", "整体", "全面", "概括", "综述", "全局", "所有", "全部",
    "归纳", "汇总", "综合", "宏观", "整个", "全文",
    "summary", "overview", "overall", "global", "all", "summarize",
})


def _is_global_query(query: str) -> bool:
    """根据关键词判断是否应使用 Global Query 模式。"""
    q_lower = query.lower()
    return any(kw in q_lower for kw in _GLOBAL_KEYWORDS)


class GraphRetriever:
    """
    T18.6 · GraphRAG 统一检索入口。

    Usage:
        retriever = GraphRetriever(db=db, mode="auto")
        chunks = await retriever.retrieve(query="苹果公司的主要产品有哪些？")
    """

    def __init__(
        self,
        db: Session,
        mode: str = "auto",
    ) -> None:
        """
        Args:
            db:   SQLAlchemy Session（LocalRetriever 补全 chunk 内容用）
            mode: "local" | "global" | "auto"
        """
        self.db = db
        self.mode = mode

    async def retrieve(
        self,
        query: str,
        top_k: int = 10,
    ) -> list[RetrievedChunk]:
        """
        根据 mode 选择检索策略，返回 RetrievedChunk 列表。

        Args:
            query: 用户查询
            top_k: 返回条数上限
              - local 模式：原始 chunk 数量上限
              - global 模式：参与 Map 的社区数（取 min(top_k, 5)）

        Returns:
            RetrievedChunk 列表，source 字段为 "graph:local" 或 "graph:global"
        """
        effective_mode = self.mode
        if effective_mode == "auto":
            effective_mode = "global" if _is_global_query(query) else "local"

        logger.info(
            f"[GraphRetriever] mode={self.mode!r} → {effective_mode!r}  "
            f"query={query[:60]!r}"
        )

        if effective_mode == "local":
            retriever = LocalRetriever(db=self.db)
            return await retriever.retrieve(query, top_k=top_k)

        # global
        retriever = GlobalRetriever()
        return await retriever.retrieve(query, top_n=min(top_k, 5))
