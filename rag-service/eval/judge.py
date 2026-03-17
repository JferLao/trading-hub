"""
T14.3  生成指标（LLM-as-Judge）

Faithfulness     答案是否忠实于检索到的上下文（不编造）
Answer Relevance 答案是否回答了用户的问题

用结构化 prompt 让 LLM 只输出一个 0~1 的浮点数，解析后返回。
复用 core/generator.py 中的 get_generator()，不引入额外依赖。
"""

from __future__ import annotations

import re

from loguru import logger

from models.schemas import RetrievedChunk

_FAITHFULNESS_PROMPT = """\
你是一个专业的 RAG 系统评测专家。

请评估下方【答案】是否完全基于【参考资料】，没有编造资料中不存在的内容。

【参考资料】
{context}

【答案】
{answer}

评分标准：
1.0 = 答案完全来自参考资料，无任何编造
0.5 = 答案大部分来自参考资料，有少量推断
0.0 = 答案包含大量参考资料中没有的内容

请只输出一个 0 到 1 之间的两位小数，不要输出任何其他内容。"""

_RELEVANCE_PROMPT = """\
你是一个专业的 RAG 系统评测专家。

请评估下方【答案】是否充分回答了【问题】。

【问题】
{question}

【答案】
{answer}

评分标准：
1.0 = 答案完整、准确地回答了问题
0.5 = 答案部分回答了问题，但有遗漏或偏差
0.0 = 答案完全没有回答问题

请只输出一个 0 到 1 之间的两位小数，不要输出任何其他内容。"""


def _parse_score(text: str) -> float | None:
    """从 LLM 输出中提取第一个浮点数，解析失败返回 None。"""
    match = re.search(r"\d+\.?\d*", text.strip())
    if match:
        val = float(match.group())
        return max(0.0, min(1.0, val))  # 截断到 [0, 1]
    return None


async def score_faithfulness(
    answer: str,
    chunks: list[RetrievedChunk],
    generator,
) -> float | None:
    """
    Faithfulness：答案是否忠实于检索到的上下文。

    Args:
        answer:    LLM 生成的答案
        chunks:    进入 context 的 RetrievedChunk 列表
        generator: BaseGenerator 实例（复用 get_generator()）

    Returns:
        0~1 分，None 表示 LLM 调用失败或解析失败。
    """
    if not chunks:
        return None

    context = "\n\n".join(
        f"[{i}] {c.content}" for i, c in enumerate(chunks, start=1)
    )
    prompt = _FAITHFULNESS_PROMPT.format(context=context, answer=answer)
    messages = [{"role": "user", "content": prompt}]

    try:
        raw = await generator.generate(messages)
        score = _parse_score(raw)
        if score is None:
            logger.warning(f"[judge] faithfulness 解析失败，原始输出: {raw!r}")
        return score
    except Exception as e:
        logger.warning(f"[judge] faithfulness 调用失败: {e}")
        return None


async def score_answer_relevance(
    question: str,
    answer: str,
    generator,
) -> float | None:
    """
    Answer Relevance：答案是否回答了用户的问题。

    Returns:
        0~1 分，None 表示调用或解析失败。
    """
    prompt = _RELEVANCE_PROMPT.format(question=question, answer=answer)
    messages = [{"role": "user", "content": prompt}]

    try:
        raw = await generator.generate(messages)
        score = _parse_score(raw)
        if score is None:
            logger.warning(f"[judge] answer_relevance 解析失败，原始输出: {raw!r}")
        return score
    except Exception as e:
        logger.warning(f"[judge] answer_relevance 调用失败: {e}")
        return None
