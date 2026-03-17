"""
T18.4  Global Query 社区召回：query embed → 余弦相似度 → Top-N 社区
T18.5  Global Query Map-Reduce：
         Map    — 并发为每个社区调 LLM，生成局部回答（asyncio.gather）
         Reduce — 汇总局部回答，调 LLM 综合生成最终回答

数据流：
  query
    ↓ embed_one()                       查询向量化
  query_embedding: list[float]
    ↓ find_relevant_communities()       余弦相似度排序
  top_communities: list[dict]
    ↓ asyncio.gather(_map_one × N)      并发 Map
  partial_answers: [(community_id, answer), ...]
    ↓ _reduce()                         Reduce 综合
  final_answer: str
    ↓ 封装                              RetrievedChunk(source="graph:global")
"""

from __future__ import annotations

import asyncio
import math

from loguru import logger
from openai import AsyncOpenAI

from config import settings
from core.embedder import get_embedder
import storage.neo4j_client as neo4j_store
from models.schemas import RetrievedChunk


# ── T18.4 · 社区相似度召回 ────────────────────────────────────────────────────

def _cosine_similarity(a: list[float], b: list[float]) -> float:
    """计算两个向量的余弦相似度（无外部依赖）。"""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def find_relevant_communities(
    query_embedding: list[float],
    top_n: int = 5,
) -> list[dict]:
    """
    T18.4 · 将 query embedding 与所有社区 embedding 做余弦相似度，返回 Top-N 社区。

    所有社区 embedding 存储在 Neo4j Community 节点上（build_communities.py 写入）。
    此函数每次从 Neo4j 全量加载（社区数通常 < 1000，内存开销可接受）。

    Args:
        query_embedding: 查询向量（维度与社区 embedding 一致）
        top_n:           返回社区数量

    Returns:
        [{community_id, summary, entity_names, entity_count, similarity}, ...]
        按 similarity 降序
    """
    communities = neo4j_store.get_all_communities()
    if not communities:
        logger.warning("[GlobalRetriever] Neo4j 中无社区数据，请先运行 build_communities.py")
        return []

    scored: list[dict] = []
    for c in communities:
        emb = c.get("embedding")
        if not emb:
            continue
        sim = _cosine_similarity(query_embedding, emb)
        scored.append({**c, "similarity": sim})

    scored.sort(key=lambda x: x["similarity"], reverse=True)
    top = scored[:top_n]

    logger.info(
        f"[GlobalRetriever] 社区总数={len(communities)}，"
        f"Top-{top_n} 相似度: {[round(c['similarity'], 3) for c in top]}"
    )
    return top


# ── T18.5 · Map-Reduce 生成 ───────────────────────────────────────────────────

_MAP_SYSTEM = """\
你是知识图谱问答专家。根据下面的社区摘要，尝试部分回答用户的问题。
如果社区内容与问题无关，只需回复"无相关信息"。
回答简洁（100字以内），不要编造摘要中没有的内容。"""

_REDUCE_SYSTEM = """\
你是知识图谱问答专家。
下面是基于不同知识社区的多个局部回答，请综合它们给出一个完整、连贯的最终回答。
要求：去除重复内容，忽略"无相关信息"的条目，保持客观准确，不超过 300 字。"""


async def _map_one(
    client: AsyncOpenAI,
    query: str,
    community: dict,
) -> tuple[int, str]:
    """Map 阶段：对单个社区生成局部回答。"""
    entity_preview = ", ".join((community.get("entity_names") or [])[:10])
    community_text = (
        f"社区摘要：{community['summary']}\n"
        f"包含实体：{entity_preview}"
    )
    try:
        resp = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": _MAP_SYSTEM},
                {"role": "user",   "content": f"问题：{query}\n\n{community_text}"},
            ],
            max_tokens=200,
            temperature=0.2,
        )
        answer = (resp.choices[0].message.content or "").strip()
    except Exception as e:
        logger.warning(f"[GlobalRetriever] Map 社区 {community['community_id']} 失败: {e}")
        answer = "无相关信息"
    return community["community_id"], answer


async def _reduce(
    client: AsyncOpenAI,
    query: str,
    partial_answers: list[tuple[int, str]],
) -> str:
    """Reduce 阶段：汇总所有局部回答，调 LLM 生成最终综合答案。"""
    valid = [
        f"来源 {cid}：{ans}"
        for cid, ans in partial_answers
        if ans and ans.strip() != "无相关信息"
    ]
    if not valid:
        return "根据知识图谱，未找到与该问题相关的信息。"

    answers_text = "\n\n".join(valid)
    try:
        resp = await client.chat.completions.create(
            model=settings.llm_model,
            messages=[
                {"role": "system", "content": _REDUCE_SYSTEM},
                {"role": "user",   "content": f"问题：{query}\n\n各来源局部回答：\n{answers_text}"},
            ],
            max_tokens=500,
            temperature=0.3,
        )
        return (resp.choices[0].message.content or "").strip()
    except Exception as e:
        logger.warning(f"[GlobalRetriever] Reduce 失败: {e}")
        return answers_text  # 降级：直接拼接局部回答


class GlobalRetriever:
    """
    T18.5 · Global Query 检索器（Map-Reduce 模式）。

    适用于宏观、跨实体的全局性问题，例如：
      - "这批文档的主要主题是什么？"
      - "整体上涉及哪些行业？"

    返回一个包含综合回答的 RetrievedChunk（source="graph:global"）。
    """

    def __init__(self) -> None:
        self.embedder = get_embedder()

    async def retrieve(
        self,
        query: str,
        top_n: int = 5,
    ) -> list[RetrievedChunk]:
        """
        执行 Global Query，返回基于社区 Map-Reduce 的综合回答。

        Args:
            query: 用户查询
            top_n: 参与 Map 阶段的社区数量

        Returns:
            包含综合回答的 RetrievedChunk 列表（通常 1 条），source="graph:global"
        """
        # Step 1: 查询向量化
        query_embedding: list[float] = await asyncio.to_thread(
            self.embedder.embed_one, query
        )

        # Step 2: 社区相似度召回
        top_communities = await asyncio.to_thread(
            find_relevant_communities, query_embedding, top_n
        )
        if not top_communities:
            return []

        # Step 3: Map — 并发为每个社区生成局部回答
        api_key = settings.llm_api_key or settings.qwen_api_key or "placeholder"
        client = AsyncOpenAI(api_key=api_key, base_url=settings.llm_base_url)

        logger.info(f"[GlobalRetriever] Map 阶段：并发处理 {len(top_communities)} 个社区")
        map_tasks = [_map_one(client, query, c) for c in top_communities]
        partial_answers: list[tuple[int, str]] = list(await asyncio.gather(*map_tasks))

        # Step 4: Reduce — 综合生成最终回答
        logger.info("[GlobalRetriever] Reduce 阶段：综合生成最终回答")
        final_answer = await _reduce(client, query, partial_answers)

        # Step 5: 封装为 RetrievedChunk
        community_ids = [c["community_id"] for c in top_communities]
        entity_names: list[str] = []
        for c in top_communities:
            entity_names.extend((c.get("entity_names") or [])[:5])

        chunk = RetrievedChunk(
            chunk_id=f"graph:global:{abs(hash(query)) % 100000}",
            doc_id="graph",
            content=final_answer,
            score=float(top_communities[0].get("similarity", 0.9)),
            source="graph:global",
            chunk_index=0,
            metadata={
                "community_ids":    community_ids,
                "entity_names":     list(dict.fromkeys(entity_names))[:20],  # 去重保序
                "top_similarities": [round(c["similarity"], 3) for c in top_communities],
            },
        )

        logger.info(
            f"[GlobalRetriever] 完成，社区={community_ids}，答案长度={len(final_answer)}"
        )
        return [chunk]
