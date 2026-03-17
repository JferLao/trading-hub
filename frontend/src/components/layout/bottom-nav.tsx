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
} from "lucide-react";
import { cn } from "@/lib/utils";

const navItems = [
  { href: "/dashboard/market", icon: BarChart2, label: "行情" },
  { href: "/dashboard/portfolio", icon: BriefcaseBusiness, label: "持仓" },
  { href: "/dashboard/trading", icon: TrendingUp, label: "交易" },
  { href: "/dashboard/analysis", icon: FlaskConical, label: "分析" },
  { href: "/dashboard/ai", icon: Bot, label: "AI" },
  { href: "/dashboard/knowledge", icon: BookOpen, label: "知识库" },
];

export default function BottomNav() {
  const pathname = usePathname();

  return (
    <nav className="md:hidden fixed bottom-0 left-0 right-0 z-50 bg-[#0f1629] border-t border-slate-800">
      {/* 安全区适配 iPhone 刘海屏 */}
      <div className="flex items-stretch pb-safe">
        {navItems.map(({ href, icon: Icon, label }) => {
          const active = pathname.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={cn(
                "flex flex-col items-center justify-center gap-1 flex-1 py-2 text-[10px] transition-colors",
                active ? "text-blue-400" : "text-slate-500"
              )}
            >
              <Icon
                className={cn(
                  "w-5 h-5 transition-transform",
                  active && "scale-110"
                )}
              />
              <span>{label}</span>
            </Link>
          );
        })}
      </div>
    </nav>
  );
}
