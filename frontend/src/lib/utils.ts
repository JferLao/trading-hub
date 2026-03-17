import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

/** 格式化价格，保留 2 位小数 */
export function formatPrice(value: number, decimals = 2): string {
  return value.toFixed(decimals);
}

/** 格式化涨跌幅，带正负号和百分号 */
export function formatChangePercent(value: number): string {
  const sign = value >= 0 ? "+" : "";
  return `${sign}${value.toFixed(2)}%`;
}

/** 格式化大数字（万、亿） */
export function formatVolume(value: number): string {
  if (value >= 1e8) return `${(value / 1e8).toFixed(2)}亿`;
  if (value >= 1e4) return `${(value / 1e4).toFixed(2)}万`;
  return value.toLocaleString();
}

/** 判断涨跌 */
export function getPriceColor(change: number): string {
  if (change > 0) return "text-bull";
  if (change < 0) return "text-bear";
  return "text-neutral-400";
}
