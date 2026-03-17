"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BarChart2,
  BriefcaseBusiness,
  TrendingUp,
  FlaskConical,
  Bot,
  BookOpen,
  Settings,
  Wallet,
  LogOut,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/store/auth";
import { useRouter } from "next/navigation";

const navItems = [
  { href: "/dashboard/market", icon: BarChart2, label: "市场行情" },
  { href: "/dashboard/portfolio", icon: BriefcaseBusiness, label: "持仓管理" },
  { href: "/dashboard/trading", icon: TrendingUp, label: "交易中心" },
  { href: "/dashboard/analysis", icon: FlaskConical, label: "量化分析" },
  { href: "/dashboard/ai", icon: Bot, label: "AI 助手" },
  { href: "/dashboard/knowledge", icon: BookOpen, label: "知识库" },
];

export default function Sidebar() {
  const pathname = usePathname();
  const logout = useAuthStore((s) => s.logout);
  const router = useRouter();

  function handleLogout() {
    logout();
    router.replace("/login");
  }

  return (
    // 移动端隐藏，md 以上 icon-only，lg 以上展示文字
    <aside className="hidden md:flex flex-col w-16 lg:w-56 h-full bg-[#0f1629] border-r border-slate-800 shrink-0">
      {/* Logo */}
      <div className="flex items-center gap-2.5 px-4 h-14 border-b border-slate-800">
        <Wallet className="w-6 h-6 text-blue-400 shrink-0" />
        <span className="hidden lg:block text-sm font-semibold text-slate-100 tracking-wide">
          Trading Agent
        </span>
      </div>

      {/* Nav */}
      <nav className="flex flex-col gap-1 flex-1 p-2 pt-4">
        {navItems.map(({ href, icon: Icon, label }) => {
          const active = pathname.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              title={label}
              className={cn(
                "flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm transition-colors",
                active
                  ? "bg-blue-600/20 text-blue-400"
                  : "text-slate-400 hover:bg-slate-800 hover:text-slate-200"
              )}
            >
              <Icon className="w-5 h-5 shrink-0" />
              <span className="hidden lg:block">{label}</span>
            </Link>
          );
        })}
      </nav>

      {/* Bottom */}
      <div className="p-2 border-t border-slate-800 space-y-1">
        <Link
          href="/dashboard/settings"
          title="设置"
          className="flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-slate-400 hover:bg-slate-800 hover:text-slate-200 transition-colors"
        >
          <Settings className="w-5 h-5 shrink-0" />
          <span className="hidden lg:block">设置</span>
        </Link>
        <button
          onClick={handleLogout}
          title="退出登录"
          className="w-full flex items-center gap-3 px-3 py-2.5 rounded-lg text-sm text-slate-400 hover:bg-red-500/10 hover:text-red-400 transition-colors"
        >
          <LogOut className="w-5 h-5 shrink-0" />
          <span className="hidden lg:block">退出登录</span>
        </button>
      </div>
    </aside>
  );
}
