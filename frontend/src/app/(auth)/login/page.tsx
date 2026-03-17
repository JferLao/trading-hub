"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { authApi } from "@/lib/api/auth";
import { useAuthStore } from "@/store/auth";
import { cn } from "@/lib/utils";

export default function LoginPage() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const login = useAuthStore((s) => s.login);

  const [form, setForm] = useState({ username: "", password: "" });
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  function handleChange(e: React.ChangeEvent<HTMLInputElement>) {
    setForm((prev) => ({ ...prev, [e.target.name]: e.target.value }));
    setError("");
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!form.username.trim() || !form.password) {
      setError("请填写用户名和密码");
      return;
    }

    setLoading(true);
    setError("");
    try {
      const { user, token } = await authApi.login(form);
      login(user, token);
      const from = searchParams.get("from") || "/dashboard/market";
      router.replace(from);
    } catch (err: unknown) {
      const msg =
        (err as { message?: string })?.message || "登录失败，请稍后重试";
      setError(msg);
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <h1 className="text-xl font-semibold text-slate-100 mb-1">欢迎回来</h1>
      <p className="text-sm text-slate-400 mb-7">登录你的账户</p>

      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        {/* 用户名 / 邮箱 */}
        <div>
          <label className="block text-xs text-slate-400 mb-1.5">
            用户名或邮箱
          </label>
          <input
            name="username"
            type="text"
            autoComplete="username"
            value={form.username}
            onChange={handleChange}
            placeholder="请输入用户名或邮箱"
            className={cn(
              "w-full px-3 py-2.5 rounded-lg text-sm bg-[#0f1629] border text-slate-100",
              "placeholder:text-slate-600 outline-none transition-colors",
              "focus:border-blue-500",
              error ? "border-red-500/60" : "border-slate-700"
            )}
          />
        </div>

        {/* 密码 */}
        <div>
          <label className="block text-xs text-slate-400 mb-1.5">密码</label>
          <div className="relative">
            <input
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="current-password"
              value={form.password}
              onChange={handleChange}
              placeholder="请输入密码"
              className={cn(
                "w-full px-3 py-2.5 pr-10 rounded-lg text-sm bg-[#0f1629] border text-slate-100",
                "placeholder:text-slate-600 outline-none transition-colors",
                "focus:border-blue-500",
                error ? "border-red-500/60" : "border-slate-700"
              )}
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300 transition-colors"
            >
              {showPassword ? (
                <EyeOff className="w-4 h-4" />
              ) : (
                <Eye className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>

        {/* 错误提示 */}
        {error && (
          <p className="text-xs text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2">
            {error}
          </p>
        )}

        {/* 提交 */}
        <button
          type="submit"
          disabled={loading}
          className={cn(
            "w-full py-2.5 rounded-lg text-sm font-medium transition-colors mt-2",
            "bg-blue-600 hover:bg-blue-500 text-white",
            "disabled:opacity-60 disabled:cursor-not-allowed",
            "flex items-center justify-center gap-2"
          )}
        >
          {loading && <Loader2 className="w-4 h-4 animate-spin" />}
          {loading ? "登录中..." : "登录"}
        </button>
      </form>

      {/* 跳转注册 */}
      <p className="text-center text-xs text-slate-500 mt-6">
        还没有账户？{" "}
        <Link
          href="/register"
          className="text-blue-400 hover:text-blue-300 transition-colors"
        >
          立即注册
        </Link>
      </p>
    </>
  );
}
