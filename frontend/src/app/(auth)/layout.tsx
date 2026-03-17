import { Wallet } from "lucide-react";

export default function AuthLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <div className="min-h-screen bg-[#0a0e1a] flex flex-col items-center justify-center px-4">
      {/* Logo */}
      <div className="flex items-center gap-2 mb-8">
        <Wallet className="w-7 h-7 text-blue-400" />
        <span className="text-lg font-semibold text-slate-100 tracking-wide">
          Trading Agent
        </span>
      </div>

      {/* Card：桌面端有卡片边框，移动端铺满 */}
      <div className="w-full max-w-sm bg-[#141c2e] rounded-2xl border border-slate-800 p-8 shadow-2xl">
        {children}
      </div>

      <p className="mt-6 text-xs text-slate-600">
        投资有风险，操作需谨慎
      </p>
    </div>
  );
}
