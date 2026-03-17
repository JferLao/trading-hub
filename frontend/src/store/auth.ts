"use client";

import { create } from "zustand";
import { persist } from "zustand/middleware";
import type { User } from "@/types/common";

interface AuthState {
  user: User | null;
  token: string | null;
  isAuthenticated: boolean;
  login: (user: User, token: string) => void;
  logout: () => void;
}

function setTokenCookie(token: string) {
  // 给 Next.js middleware 用（不含 httpOnly，仅作路由守卫）
  document.cookie = `auth-token=${token}; path=/; max-age=${60 * 60 * 24 * 7}; SameSite=Lax`;
}

function clearTokenCookie() {
  document.cookie = "auth-token=; path=/; max-age=0";
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      user: null,
      token: null,
      isAuthenticated: false,

      login: (user, token) => {
        localStorage.setItem("access_token", token);
        setTokenCookie(token);
        set({ user, token, isAuthenticated: true });
      },

      logout: () => {
        localStorage.removeItem("access_token");
        clearTokenCookie();
        set({ user: null, token: null, isAuthenticated: false });
      },
    }),
    { name: "auth-storage" }
  )
);
