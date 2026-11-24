import axios, { type AxiosAdapter, isAxiosError } from "axios";

import { API_ORIGIN, api } from "@/lib/api";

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

/**
 * Exchanges the renewal credential for a new pair (identity-service rotates
 * it). Uses a bare client, so no interceptor runs for this call; `adapter`
 * lets it share the transport of the request that triggered it.
 */
export async function refresh(
  refreshToken: string,
  adapter?: AxiosAdapter,
): Promise<TokenResponse> {
  const { data } = await axios.post<TokenResponse>(
    `${API_ORIGIN}${AUTH}/refresh`,
    { refresh_token: refreshToken },
    { timeout: 10_000, ...(adapter ? { adapter } : {}) },
  );
  return data;
}

export async function fetchMe(): Promise<Account> {
  const { data } = await api.get<Account>(`${AUTH}/me`);
  return data;
}

/** Registration offers only these Roles (requirement 1.3). */
export type SelfServiceRole = Extract<Role, "Candidate" | "Referrer">;

export interface RegisterInput {
  email: string;
  password: string;
  role: SelfServiceRole;
}

export async function register(input: RegisterInput): Promise<Account> {
  const { data } = await api.post<Account>(`${AUTH}/register`, input, {
    timeout: 30_000,
  });
  return data;
}

export async function verifyEmail(token: string): Promise<Account> {
  const { data } = await api.post<Account>(
    `${AUTH}/verify-email`,
    { token },
    { timeout: 15_000 },
  );
  return data;
}

export async function resendVerification(email: string): Promise<void> {
  await api.post(`${AUTH}/resend-verification`, { email });
}

export async function requestPasswordReset(email: string): Promise<void> {
  await api.post(`${AUTH}/password-reset/request`, { email });
}

export async function confirmPasswordReset(
  token: string,
  password: string,
): Promise<void> {
  await api.post(`${AUTH}/password-reset/confirm`, { token, password });
}

/** How an auth screen reacts to a failed request (design 3.7 table). */
export type AuthFailure =
  | { kind: "conflict" }
  | { kind: "invalid_token" }
  | { kind: "validation"; field: string | undefined }
  | { kind: "forbidden" }
  | { kind: "retryable" };

export function classifyAuthError(error: unknown): AuthFailure {
  if (!isAxiosError(error) || !error.response) return { kind: "retryable" };
  const code = errorCode(error);
  const status = error.response.status;
  if (code === "conflict" || status === 409) return { kind: "conflict" };
  if (code === "invalid_token") return { kind: "invalid_token" };
  if (code === "validation_error" || status === 422) {
    return { kind: "validation", field: errorField(error) };
  }
  if (code === "forbidden" || status === 403) return { kind: "forbidden" };
  return { kind: "retryable" };
}

/** The envelope's `field` (or first of `fields`), if any. */
export function errorField(error: unknown): string | undefined {
  if (!isAxiosError(error)) return undefined;
  const body: unknown = error.response?.data;
  if (typeof body !== "object" || body === null || !("error" in body)) {
    return undefined;
  }
  const inner = (body as { error?: { field?: unknown; fields?: unknown } })
    .error;
  if (typeof inner?.field === "string") return inner.field;
  if (Array.isArray(inner?.fields)) {
    const first: unknown = inner.fields[0];
    if (typeof first === "string") return first;
    if (typeof first === "object" && first !== null && "field" in first) {
      const name = (first as { field?: unknown }).field;
      if (typeof name === "string") return name;
    }
  }
  return undefined;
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
