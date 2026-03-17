import apiClient from "./client";
import type { Portfolio, Position, Trade } from "@/types/portfolio";

export const portfolioApi = {
  /** 获取持仓概览 */
  getPortfolio(): Promise<Portfolio> {
    return apiClient.get("/portfolio");
  },

  /** 获取持仓列表 */
  getPositions(): Promise<Position[]> {
    return apiClient.get("/portfolio/positions");
  },

  /** 获取交易记录 */
  getTrades(params?: { page?: number; limit?: number }): Promise<Trade[]> {
    return apiClient.get("/portfolio/trades", { params });
  },
};
