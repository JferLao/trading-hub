import apiClient from "./client";
import type { User } from "@/types/common";

export interface LoginPayload {
  username: string;
  password: string;
}

export interface RegisterPayload {
  username: string;
  email: string;
  password: string;
}

export interface AuthResponse {
  user: User;
  token: string;
}

export const authApi = {
  login(payload: LoginPayload): Promise<AuthResponse> {
    return apiClient.post("/auth/login", payload);
  },

  register(payload: RegisterPayload): Promise<AuthResponse> {
    return apiClient.post("/auth/register", payload);
  },

  /** 获取当前用户信息（token 校验） */
  me(): Promise<User> {
    return apiClient.get("/auth/me");
  },
};
