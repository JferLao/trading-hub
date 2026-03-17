from typing import Generator, Optional
from flask import current_app


class AIService:
    """
    AI 服务，支持 OpenAI 和 Anthropic Claude。
    """

    def _get_client(self, provider: str = "anthropic"):
        if provider == "anthropic":
            import anthropic
            return anthropic.Anthropic(
                api_key=current_app.config["ANTHROPIC_API_KEY"]
            )
        else:
            import openai
            return openai.OpenAI(
                api_key=current_app.config["OPENAI_API_KEY"]
            )

    def chat_stream(self, messages: list[dict]) -> Generator[str, None, None]:
        """流式对话（Anthropic Claude）"""
        client = self._get_client("anthropic")
        system_prompt = (
            "你是一位专业的金融分析师和量化交易专家，"
            "擅长 A 股市场分析、技术面分析、基本面研究和量化策略。"
            "请以专业、客观的态度提供分析和建议，并提示投资风险。"
        )
        with client.messages.stream(
            model="claude-opus-4-6",
            max_tokens=2048,
            system=system_prompt,
            messages=[
                {"role": m["role"], "content": m["content"]} for m in messages
            ],
        ) as stream:
            for text in stream.text_stream:
                yield text

    def analyze_stock(self, symbol: Optional[str], question: str) -> str:
        """生成股票分析报告"""
        client = self._get_client("anthropic")
        prompt = f"请分析股票 {symbol}：{question}" if symbol else question
        message = client.messages.create(
            model="claude-opus-4-6",
            max_tokens=2048,
            messages=[{"role": "user", "content": prompt}],
        )
        return message.content[0].text

    def assess_risk(self, portfolio_id: int) -> dict:
        """组合风险评估"""
        # TODO: 从数据库获取持仓数据后发送给大模型分析
        return {
            "risk_score": 65,
            "level": "中等",
            "suggestions": [
                "当前组合集中度偏高，建议适当分散配置",
                "科技板块占比超过 40%，建议控制行业集中度",
            ],
        }
