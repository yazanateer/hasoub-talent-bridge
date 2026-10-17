import { isAxiosError } from "axios";

import { api } from "@/lib/api";

export const ROLES = ["HL_Admin", "Candidate", "Referrer"] as const;
export type Role = (typeof ROLES)[number];

export interface Account {
  id: string;
  email: string;
  role: Role;
  account_state: "Unverified" | "Active" | "Disabled";
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: "bearer";
  expires_in: number;
  refresh_token: string | null;
}

export interface Credentials {
  email: string;
  password: string;
}

const AUTH = "/identity/auth";

export async function login(credentials: Credentials): Promise<TokenResponse> {
  const { data } = await api.post<TokenResponse>(`${AUTH}/login`, credentials);
  return data;
}

export async function logout(refreshToken: string): Promise<void> {
  await api.post(`${AUTH}/logout`, { refresh_token: refreshToken });
}

export async function fetchMe(): Promise<Account> {
  const { data } = await api.get<Account>(`${AUTH}/me`);
  return data;
}

/** The backend error envelope's `code`, if the error carries one. */
export function errorCode(error: unknown): string | undefined {
  if (!isAxiosError(error)) return undefined;
  const body: unknown = error.response?.data;
  if (typeof body === "object" && body !== null && "error" in body) {
    const inner = (body as { error?: { code?: unknown } }).error;
    if (typeof inner?.code === "string") return inner.code;
  }
  return undefined;
}
