export interface Portfolio {
  id: string;
  name: string;
  total_value: number;     // 总资产
  cash: number;            // 现金
  market_value: number;    // 持仓市值
  total_profit: number;    // 总盈亏
  total_profit_pct: number;// 总盈亏率
  day_profit: number;      // 当日盈亏
  day_profit_pct: number;  // 当日盈亏率
  updated_at: string;
}

export interface Position {
  id: string;
  symbol: string;
  name: string;
  quantity: number;        // 持仓数量
  cost_price: number;      // 持仓成本
  current_price: number;   // 当前价格
  market_value: number;    // 持仓市值
  profit: number;          // 盈亏
  profit_pct: number;      // 盈亏率
  day_profit: number;      // 当日盈亏
  weight: number;          // 仓位占比 (%)
}

export interface Trade {
  id: string;
  symbol: string;
  name: string;
  side: "buy" | "sell";
  quantity: number;
  price: number;
  amount: number;
  status: "pending" | "filled" | "cancelled" | "failed";
  created_at: string;
  filled_at?: string;
}
