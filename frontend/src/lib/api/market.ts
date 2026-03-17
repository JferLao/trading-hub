import apiClient from "./client";
import type { Stock, MarketIndex, Kline } from "@/types/market";

export const marketApi = {
  /** 获取指数列表 */
  getIndices(): Promise<MarketIndex[]> {
    return apiClient.get("/market/indices");
  },

  /** 搜索股票 */
  searchStocks(keyword: string): Promise<Stock[]> {
    return apiClient.get("/market/search", { params: { q: keyword } });
  },

  /** 获取 K 线数据 */
  getKline(
    symbol: string,
    period: "1m" | "5m" | "15m" | "30m" | "1h" | "1d" | "1w",
    limit?: number
  ): Promise<Kline[]> {
    return apiClient.get(`/market/kline/${symbol}`, {
      params: { period, limit },
    });
  },

  /** 获取实时报价 */
  getQuote(symbol: string): Promise<Stock> {
    return apiClient.get(`/market/quote/${symbol}`);
  },
};
