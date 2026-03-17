"use client";

import { Bell, LogOut, Wallet } from "lucide-react";
import { useAuthStore } from "@/store/auth";
import { useRouter } from "next/navigation";

export default function Header() {
  const { user, logout } = useAuthStore();
  const router = useRouter();

  function handleLogout() {
    logout();
    router.replace("/login");
  }

  return (
    <header className="flex items-center justify-between h-14 px-4 bg-[#0f1629] border-b border-slate-800 shrink-0">
      {/* 左侧：移动端显示 Logo，桌面端显示市场状态 */}
      <div className="flex items-center gap-3">
        {/* Logo 仅在移动端显示（桌面端 Sidebar 已有） */}
        <div className="flex items-center gap-2 md:hidden">
          <Wallet className="w-5 h-5 text-blue-400" />
          <span className="text-sm font-semibold text-slate-100">Trading Agent</span>
        </div>

        {/* 市场状态（md 以上显示） */}
        <div className="hidden md:flex items-center gap-4">
          <div className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-green-500 animate-pulse" />
            <span className="text-xs text-slate-400">市场开盘</span>
          </div>
          <MarketClock />
        </div>
      </div>

      {/* 右侧操作区 */}
      <div className="flex items-center gap-1">
        <button className="relative p-2 rounded-lg text-slate-400 hover:bg-slate-800 hover:text-slate-200 transition-colors">
          <Bell className="w-4 h-4" />
          <span className="absolute top-1.5 right-1.5 w-1.5 h-1.5 bg-red-500 rounded-full" />
        </button>

        {/* 用户头像区 */}
        <div className="flex items-center gap-2 pl-1">
          <div className="w-7 h-7 rounded-full bg-blue-600/30 border border-blue-500/40 flex items-center justify-center">
            <span className="text-xs text-blue-300 font-medium">
              {user?.username?.[0]?.toUpperCase() ?? "U"}
            </span>
          </div>
          {/* 用户名仅桌面显示 */}
          <span className="hidden sm:block text-xs text-slate-300">
            {user?.username ?? "用户"}
          </span>
        </div>

        {/* 退出（移动端显示，桌面端在 Sidebar 里） */}
        <button
          onClick={handleLogout}
          title="退出登录"
          className="md:hidden p-2 rounded-lg text-slate-400 hover:bg-red-500/10 hover:text-red-400 transition-colors"
        >
          <LogOut className="w-4 h-4" />
        </button>
      </div>
    </header>
  );
}

function MarketClock() {
  // 简单客户端时钟
  return (
    <span className="text-xs text-slate-500 font-mono tabular-nums">
      {new Date().toLocaleString("zh-CN", {
        month: "2-digit",
        day: "2-digit",
        hour: "2-digit",
        minute: "2-digit",
      })}
    </span>
  );
}
