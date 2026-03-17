import type { Metadata, Viewport } from "next";
import { Geist, Geist_Mono } from "next/font/google";
import "./globals.css";
import Providers from "@/components/providers";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: "Trading Agent - 智能金融工作台",
  description: "AI 驱动的综合金融分析与交易工作台",
  // PWA / H5 相关
  appleWebApp: {
    capable: true,
    statusBarStyle: "black-translucent",
    title: "Trading Agent",
  },
};

export const viewport: Viewport = {
  // 禁止用户手动缩放，保持原生 App 体验
  width: "device-width",
  initialScale: 1,
  maximumScale: 1,
  userScalable: false,
  // iOS 状态栏颜色
  themeColor: "#0a0e1a",
  // 支持 iPhone 安全区 env(safe-area-inset-*)
  viewportFit: "cover",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body className={`${geistSans.variable} ${geistMono.variable} antialiased`}>
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
