import { useQuery } from "@tanstack/react-query";
import { marketApi } from "@/lib/api/market";
import type { KlinePeriod } from "@/types/market";

export function useKline(symbol: string, period: KlinePeriod = "1d") {
  return useQuery({
    queryKey: ["kline", symbol, period],
    queryFn: () => marketApi.getKline(symbol, period),
    enabled: !!symbol,
    staleTime: period === "1d" ? 60_000 : 10_000,
  });
}

export function useQuote(symbol: string) {
  return useQuery({
    queryKey: ["quote", symbol],
    queryFn: () => marketApi.getQuote(symbol),
    enabled: !!symbol,
    refetchInterval: 3_000, // 3s 刷新
  });
}

export function useMarketIndices() {
  return useQuery({
    queryKey: ["market", "indices"],
    queryFn: () => marketApi.getIndices(),
    refetchInterval: 5_000,
  });
}
