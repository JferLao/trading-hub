"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Eye, EyeOff, Loader2 } from "lucide-react";
import { authApi } from "@/lib/api/auth";
import { useAuthStore } from "@/store/auth";
import { cn } from "@/lib/utils";

interface FormState {
  username: string;
  email: string;
  password: string;
  confirmPassword: string;
}

interface FormErrors {
  username?: string;
  email?: string;
  password?: string;
  confirmPassword?: string;
  submit?: string;
}

function validate(form: FormState): FormErrors {
  const errors: FormErrors = {};
  if (!form.username.trim()) errors.username = "请输入用户名";
  else if (form.username.length < 3) errors.username = "用户名至少 3 个字符";

  if (!form.email.trim()) errors.email = "请输入邮箱";
  else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email))
    errors.email = "邮箱格式不正确";

  if (!form.password) errors.password = "请输入密码";
  else if (form.password.length < 8) errors.password = "密码至少 8 位";

  if (!form.confirmPassword) errors.confirmPassword = "请确认密码";
  else if (form.password !== form.confirmPassword)
    errors.confirmPassword = "两次密码不一致";

  return errors;
}

export default function RegisterPage() {
  const router = useRouter();
  const login = useAuthStore((s) => s.login);

  const [form, setForm] = useState<FormState>({
    username: "",
    email: "",
    password: "",
    confirmPassword: "",
  });
  const [showPassword, setShowPassword] = useState(false);
  const [loading, setLoading] = useState(false);
  const [errors, setErrors] = useState<FormErrors>({});

  function handleChange(e: React.ChangeEvent<HTMLInputElement>) {
    const { name, value } = e.target;
    setForm((prev) => ({ ...prev, [name]: value }));
    setErrors((prev) => ({ ...prev, [name]: undefined, submit: undefined }));
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const validationErrors = validate(form);
    if (Object.keys(validationErrors).length > 0) {
      setErrors(validationErrors);
      return;
    }

    setLoading(true);
    try {
      const { user, token } = await authApi.register({
        username: form.username,
        email: form.email,
        password: form.password,
      });
      login(user, token);
      router.replace("/dashboard/market");
    } catch (err: unknown) {
      const msg =
        (err as { message?: string })?.message || "注册失败，请稍后重试";
      setErrors({ submit: msg });
    } finally {
      setLoading(false);
    }
  }

  return (
    <>
      <h1 className="text-xl font-semibold text-slate-100 mb-1">创建账户</h1>
      <p className="text-sm text-slate-400 mb-7">开始你的智能投资之旅</p>

      <form onSubmit={handleSubmit} className="space-y-4" noValidate>
        {/* 用户名 */}
        <Field
          label="用户名"
          name="username"
          type="text"
          autoComplete="username"
          value={form.username}
          placeholder="3~20 个字符"
          error={errors.username}
          onChange={handleChange}
        />

        {/* 邮箱 */}
        <Field
          label="邮箱"
          name="email"
          type="email"
          autoComplete="email"
          value={form.email}
          placeholder="your@email.com"
          error={errors.email}
          onChange={handleChange}
        />

        {/* 密码 */}
        <div>
          <label className="block text-xs text-slate-400 mb-1.5">密码</label>
          <div className="relative">
            <input
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete="new-password"
              value={form.password}
              onChange={handleChange}
              placeholder="至少 8 位"
              className={cn(
                "w-full px-3 py-2.5 pr-10 rounded-lg text-sm bg-[#0f1629] border text-slate-100",
                "placeholder:text-slate-600 outline-none transition-colors focus:border-blue-500",
                errors.password ? "border-red-500/60" : "border-slate-700"
              )}
            />
            <button
              type="button"
              onClick={() => setShowPassword((v) => !v)}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-slate-500 hover:text-slate-300"
            >
              {showPassword ? (
                <EyeOff className="w-4 h-4" />
              ) : (
                <Eye className="w-4 h-4" />
              )}
            </button>
          </div>
          {errors.password && (
            <p className="text-xs text-red-400 mt-1">{errors.password}</p>
          )}
        </div>

        {/* 确认密码 */}
        <Field
          label="确认密码"
          name="confirmPassword"
          type="password"
          autoComplete="new-password"
          value={form.confirmPassword}
          placeholder="再次输入密码"
          error={errors.confirmPassword}
          onChange={handleChange}
        />

        {/* 全局错误 */}
        {errors.submit && (
          <p className="text-xs text-red-400 bg-red-500/10 border border-red-500/20 rounded-lg px-3 py-2">
            {errors.submit}
          </p>
        )}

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
          {loading ? "注册中..." : "注册"}
        </button>
      </form>

      <p className="text-center text-xs text-slate-500 mt-6">
        已有账户？{" "}
        <Link
          href="/login"
          className="text-blue-400 hover:text-blue-300 transition-colors"
        >
          立即登录
        </Link>
      </p>
    </>
  );
}

// 通用输入框组件（页面内部用）
function Field({
  label,
  name,
  type,
  autoComplete,
  value,
  placeholder,
  error,
  onChange,
}: {
  label: string;
  name: string;
  type: string;
  autoComplete?: string;
  value: string;
  placeholder?: string;
  error?: string;
  onChange: (e: React.ChangeEvent<HTMLInputElement>) => void;
}) {
  return (
    <div>
      <label className="block text-xs text-slate-400 mb-1.5">{label}</label>
      <input
        name={name}
        type={type}
        autoComplete={autoComplete}
        value={value}
        placeholder={placeholder}
        onChange={onChange}
        className={cn(
          "w-full px-3 py-2.5 rounded-lg text-sm bg-[#0f1629] border text-slate-100",
          "placeholder:text-slate-600 outline-none transition-colors focus:border-blue-500",
          error ? "border-red-500/60" : "border-slate-700"
        )}
      />
      {error && <p className="text-xs text-red-400 mt-1">{error}</p>}
    </div>
  );
}
