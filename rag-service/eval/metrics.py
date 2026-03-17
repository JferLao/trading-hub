"""
T14.2  检索指标（纯数学，不调 LLM）
  - Recall@K      期望 chunk 是否出现在 top-K 结果中
  - Precision@K   top-K 中有多少是相关的
  - MRR           期望 chunk 的平均倒数排名
  - NDCG@K        归一化折损累积增益

T14.4  端到端指标
  - Answer Correctness   生成答案与标准答案的语义相似度（余弦）
  - Context Precision    检索到的 chunk 中相关的比例（= Precision@K）
  - Context Recall       期望 chunk 被检索到的比例（= Recall@K）
"""

from __future__ import annotations

import math


# ── T14.2 · 检索指标 ──────────────────────────────────────────────────────────

def recall_at_k(
    retrieved_ids: list[str],
    expected_ids: list[str],
    k: int,
) -> float:
    """
    Recall@K = |retrieved[:k] ∩ expected| / |expected|

    衡量"期望命中的 chunk 有多少被找到了"。
    expected_ids 为空时返回 0.0（无法评测）。
    """
    if not expected_ids:
        return 0.0
    top_k = set(retrieved_ids[:k])
    return len(top_k & set(expected_ids)) / len(expected_ids)


def precision_at_k(
    retrieved_ids: list[str],
    expected_ids: list[str],
    k: int,
) -> float:
    """
    Precision@K = |retrieved[:k] ∩ expected| / k

    衡量"返回的 top-K 中有多少是真正相关的"。
    """
    if k == 0:
        return 0.0
    top_k = set(retrieved_ids[:k])
    return len(top_k & set(expected_ids)) / k


def mrr(
    retrieved_ids: list[str],
    expected_ids: list[str],
) -> float:
    """
    Mean Reciprocal Rank = 1 / 第一个相关结果的排名

    第 1 位命中 → 1.0，第 2 位命中 → 0.5，第 3 位命中 → 0.333 ...
    没有命中 → 0.0
    """
    expected = set(expected_ids)
    for rank, cid in enumerate(retrieved_ids, start=1):
        if cid in expected:
            return 1.0 / rank
    return 0.0


def ndcg_at_k(
    retrieved_ids: list[str],
    expected_ids: list[str],
    k: int,
) -> float:
    """
    NDCG@K（Normalized Discounted Cumulative Gain）

    对排名靠前的命中给予更高权重：gain = 1/log2(rank+1)。
    用实际 DCG 除以理想 DCG（所有相关 chunk 都排在最前面）归一化。
    """
    expected = set(expected_ids)
    if not expected:
        return 0.0

    def dcg(ids: list[str]) -> float:
        return sum(
            1.0 / math.log2(rank + 1)
            for rank, cid in enumerate(ids[:k], start=1)
            if cid in expected
        )

    actual_dcg = dcg(retrieved_ids)

    # 理想情况：所有相关 chunk 排在最前面
    ideal_count = min(len(expected), k)
    ideal_dcg = sum(1.0 / math.log2(rank + 1) for rank in range(1, ideal_count + 1))

    return actual_dcg / ideal_dcg if ideal_dcg > 0 else 0.0


def retrieval_metrics(
    retrieved_ids: list[str],
    expected_ids: list[str],
    k: int,
) -> dict[str, float]:
    """
    一次性计算全部检索指标，返回 dict。
    expected_ids 为空时所有指标返回 0.0（跳过检索评测）。
    """
    if not expected_ids:
        return {"recall_at_k": 0.0, "precision_at_k": 0.0, "mrr": 0.0, "ndcg_at_k": 0.0}

    return {
        "recall_at_k":    recall_at_k(retrieved_ids, expected_ids, k),
        "precision_at_k": precision_at_k(retrieved_ids, expected_ids, k),
        "mrr":            mrr(retrieved_ids, expected_ids),
        "ndcg_at_k":      ndcg_at_k(retrieved_ids, expected_ids, k),
    }


# ── T14.4 · 端到端指标 ────────────────────────────────────────────────────────

def cosine_similarity(a: list[float], b: list[float]) -> float:
    """两个向量的余弦相似度，范围 [-1, 1]，越接近 1 越相似。"""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(x * x for x in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def answer_correctness(
    generated_answer: str,
    expected_answer: str,
    embedder,
) -> float:
    """
    T14.4 · Answer Correctness

    用 Embedder 把生成答案和标准答案各自编码成向量，
    计算余弦相似度作为语义相关性分数（0~1）。

    复用已有的 get_embedder()，不需要额外 LLM 调用。
    """
    vec_gen = embedder.embed_one(generated_answer)
    vec_exp = embedder.embed_one(expected_answer)
    sim = cosine_similarity(vec_gen, vec_exp)
    # 余弦相似度可能为负，截断到 [0, 1]
    return max(0.0, sim)
