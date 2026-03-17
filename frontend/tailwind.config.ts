import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        // 金融平台深色主题色系
        background: {
          primary: "#0a0e1a",
          secondary: "#0f1629",
          card: "#141c2e",
          elevated: "#1a2540",
        },
        brand: {
          DEFAULT: "#3b82f6",
          dark: "#2563eb",
          light: "#60a5fa",
        },
        // 行情颜色（A股规范：红涨绿跌；国际：绿涨红跌，可配置）
        bull: "#ef4444",   // 上涨/买入
        bear: "#22c55e",   // 下跌/卖出
        neutral: "#6b7280",
        // 数据可视化色板
        chart: {
          1: "#3b82f6",
          2: "#f59e0b",
          3: "#8b5cf6",
          4: "#06b6d4",
          5: "#ec4899",
        },
      },
      fontFamily: {
        mono: ["JetBrains Mono", "Fira Code", "monospace"],
      },
      animation: {
        "price-up": "priceFlash 0.5s ease-in-out",
        "price-down": "priceFlash 0.5s ease-in-out",
      },
      keyframes: {
        priceFlash: {
          "0%, 100%": { opacity: "1" },
          "50%": { opacity: "0.4" },
        },
      },
    },
  },
  plugins: [],
};

export default config;
