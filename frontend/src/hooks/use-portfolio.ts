import { useQuery } from "@tanstack/react-query";
import { portfolioApi } from "@/lib/api/portfolio";

export function usePortfolio() {
  return useQuery({
    queryKey: ["portfolio"],
    queryFn: () => portfolioApi.getPortfolio(),
    refetchInterval: 10_000,
  });
}

export function usePositions() {
  return useQuery({
    queryKey: ["portfolio", "positions"],
    queryFn: () => portfolioApi.getPositions(),
    refetchInterval: 5_000,
  });
}
