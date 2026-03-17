import { create } from "zustand";
import type { Stock } from "@/types/market";

interface MarketState {
  watchlist: Stock[];
  selectedSymbol: string | null;
  setSelectedSymbol: (symbol: string | null) => void;
  addToWatchlist: (stock: Stock) => void;
  removeFromWatchlist: (symbol: string) => void;
  updateQuote: (stock: Stock) => void;
}

export const useMarketStore = create<MarketState>((set) => ({
  watchlist: [],
  selectedSymbol: null,

  setSelectedSymbol: (symbol) => set({ selectedSymbol: symbol }),

  addToWatchlist: (stock) =>
    set((state) => ({
      watchlist: state.watchlist.some((s) => s.symbol === stock.symbol)
        ? state.watchlist
        : [...state.watchlist, stock],
    })),

  removeFromWatchlist: (symbol) =>
    set((state) => ({
      watchlist: state.watchlist.filter((s) => s.symbol !== symbol),
    })),

  updateQuote: (stock) =>
    set((state) => ({
      watchlist: state.watchlist.map((s) =>
        s.symbol === stock.symbol ? stock : s
      ),
    })),
}));
