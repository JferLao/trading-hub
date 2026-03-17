export interface Stock {
  symbol: string;      // 股票代码，如 "000001.SZ"
  name: string;        // 股票名称
  price: number;       // 当前价格
  change: number;      // 涨跌额
  change_pct: number;  // 涨跌幅 (%)
  volume: number;      // 成交量
  turnover: number;    // 成交额
  open: number;
  high: number;
  low: number;
  prev_close: number;
  market_cap?: number; // 市值
  pe_ratio?: number;   // 市盈率
  updated_at: string;
}

export interface MarketIndex {
  code: string;
  name: string;
  value: number;
  change: number;
  change_pct: number;
}

export interface Kline {
  timestamp: number;   // Unix 时间戳（毫秒）
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  turnover: number;
}

export type KlinePeriod = "1m" | "5m" | "15m" | "30m" | "1h" | "1d" | "1w";
