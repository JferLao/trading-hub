import apiClient from "./client";

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface AIAnalysisRequest {
  symbol?: string;
  question: string;
  context?: Record<string, unknown>;
}

export const aiApi = {
  /** 对话接口（流式） */
  chat(messages: ChatMessage[]): Promise<ReadableStream> {
    return fetch("/api/ai/chat", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${localStorage.getItem("access_token")}`,
      },
      body: JSON.stringify({ messages }),
    }).then((res) => res.body!);
  },

  /** 股票分析报告 */
  analyzeStock(request: AIAnalysisRequest): Promise<{ report: string }> {
    return apiClient.post("/ai/analyze", request);
  },

  /** 风险评估 */
  assessRisk(portfolioId: string): Promise<{ risk_score: number; suggestions: string[] }> {
    return apiClient.get(`/ai/risk/${portfolioId}`);
  },
};
