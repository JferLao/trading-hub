"""
T12.1  抽象 Generator 接口
T12.2  OpenAI 兼容实现（切换 base_url 支持 OpenAI / DeepSeek / Qwen）
T12.3  Prompt 模板构建（system prompt + context 拼接 + token 预算控制）
T12.4  引用溯源（记录进入 context 的 chunk，构建 SourceAttribution）
T12.5  流式输出（AsyncIterator[str]）
T12.6  非流式输出（await → str）
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from typing import AsyncIterator

from loguru import logger

from config import settings
from core.reranker import build_attributions
from models.schemas import ChatMessage, RetrievedChunk, SourceAttribution

# context 窗口预算（token 粗估），留出 system prompt + history + 回答的空间
MAX_CONTEXT_TOKENS = 3000


# ── T12.1 · 抽象接口 ──────────────────────────────────────────────────────────

class BaseGenerator(ABC):
    @abstractmethod
    async def generate(self, messages: list[dict]) -> str:
        """非流式生成，等待完整回答后返回。"""

    @abstractmethod
    async def stream_generate(self, messages: list[dict]) -> AsyncIterator[str]:
        """流式生成，逐 token 返回增量文本。"""


# ── T12.2 · OpenAI 兼容实现 ───────────────────────────────────────────────────

class OpenAICompatibleGenerator(BaseGenerator):
    """
    通过 openai SDK + 可配置 base_url 支持多个 LLM 提供商：
      - OpenAI:   base_url=https://api.openai.com/v1
      - DeepSeek: base_url=https://api.deepseek.com/v1
      - Qwen:     base_url=https://dashscope.aliyuncs.com/compatible-mode/v1

    切换提供商只需修改 .env 中的 LLM_PROVIDER / LLM_BASE_URL / LLM_API_KEY。
    """

    def __init__(self) -> None:
        from openai import AsyncOpenAI

        api_key = settings.llm_api_key or settings.qwen_api_key or "placeholder"
        base_url = settings.llm_base_url

        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url)
        self._model = settings.llm_model
        logger.debug(f"[Generator] provider={settings.llm_provider} model={self._model}")

    async def generate(self, messages: list[dict]) -> str:
        """T12.6 · 非流式：等待完整响应后返回。"""
        resp = await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
        )
        return resp.choices[0].message.content or ""

    async def stream_generate(self, messages: list[dict]) -> AsyncIterator[str]:
        """T12.5 · 流式：逐 token yield 增量文本。"""
        stream = await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            stream=True,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta


# ── 单例 ──────────────────────────────────────────────────────────────────────

_generator: BaseGenerator | None = None


def get_generator() -> BaseGenerator:
    """返回全局 Generator 单例，首次调用时初始化。"""
    global _generator
    if _generator is None:
        _generator = OpenAICompatibleGenerator()
    return _generator


# ── T12.3 · Prompt 构建 ───────────────────────────────────────────────────────

def _estimate_tokens(text: str) -> int:
    """
    粗估 token 数：中文约 1 字 = 1.5 token，英文约 1 词 = 1.3 token。
    用字符数 // 2 作为保守估计，足够用于 context 预算控制。
    """
    return len(text) // 2


_SYSTEM_TEMPLATE = """\
你是一个专业的知识库问答助手。
请严格根据下方提供的参考资料回答用户问题。
如果参考资料中没有足够信息，请明确说明"根据现有资料无法回答该问题"，不要编造内容。

参考资料：
{context}"""


def build_messages(
    query: str,
    chunks: list[RetrievedChunk],
    history: list[ChatMessage],
    max_context_tokens: int = MAX_CONTEXT_TOKENS,
) -> tuple[list[dict], list[RetrievedChunk]]:
    """
    T12.3 · 构建发送给 LLM 的 messages 列表。

    context 拼接规则：
      - 按 rerank 分数降序（chunks 已排好序）逐条加入
      - 每条格式：[序号] 来源：文件名\\n内容
      - 累计 token 超过 max_context_tokens 时截断，不加入后续 chunk

    Returns:
        (messages, used_chunks)
        - messages:    发给 LLM 的完整消息列表
        - used_chunks: 实际进入 context 的 chunk（用于溯源）
    """
    used_chunks: list[RetrievedChunk] = []
    context_parts: list[str] = []
    token_budget = 0

    for i, chunk in enumerate(chunks, start=1):
        part = f"[{i}] 来源：{chunk.source or '未知'}\n{chunk.content}"
        cost = _estimate_tokens(part)
        if token_budget + cost > max_context_tokens:
            logger.debug(f"[Generator] context 预算已满，截断于第 {i} 条 chunk")
            break
        context_parts.append(part)
        used_chunks.append(chunk)
        token_budget += cost

    context = "\n\n".join(context_parts) if context_parts else "（无相关资料）"
    system_content = _SYSTEM_TEMPLATE.format(context=context)

    messages: list[dict] = [{"role": "system", "content": system_content}]

    # T13.2 · 多轮历史
    for msg in history:
        messages.append({"role": msg.role, "content": msg.content})

    messages.append({"role": "user", "content": query})
    return messages, used_chunks


# ── T12.4 · 引用溯源 ──────────────────────────────────────────────────────────

def build_sources(used_chunks: list[RetrievedChunk]) -> list[SourceAttribution]:
    """
    T12.4 · 将进入 context 的 chunk 转为 SourceAttribution 溯源列表。
    直接复用 reranker 模块中的 build_attributions()。
    """
    return build_attributions(used_chunks)
