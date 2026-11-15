import axios, { type AxiosInstance, isAxiosError } from "axios";

import {
  NOT_AUTHORIZED_PATH,
  SIGN_IN_PATH,
  navigateTo,
} from "@/lib/auth/navigation";
import { clearSession, getAccessToken } from "@/lib/auth/sessionStore";

/** The single public API origin; internal service addresses never appear here. */
export const API_ORIGIN: string = import.meta.env.VITE_API_ORIGIN || "/api";

// Credential endpoints answer 401/403 as form errors, not as session events.
const CREDENTIAL_PATHS = [
  "/identity/auth/login",
  "/identity/auth/refresh",
  "/identity/auth/logout",
];

function isCredentialRequest(url: string | undefined): boolean {
  return CREDENTIAL_PATHS.some((path) => url?.endsWith(path));
}

// 403s the calling page explains itself (referrers-and-jobs 18.2, 18.5;
// applications-external-flow 1.8): a Candidate not yet Approved_Active, browsing
// or applying, or a Referrer not yet approved. Every other 403 still goes to the
// not-authorized view.
const PAGE_HANDLED_FORBIDDEN_CODES = new Set([
  "browsing_not_available",
  "referrer_not_approved",
  "apply_not_available",
]);

function forbiddenCode(data: unknown): string | undefined {
  if (typeof data !== "object" || data === null) return undefined;
  const error = (data as { error?: { code?: unknown } }).error;
  return typeof error?.code === "string" ? error.code : undefined;
}

export function installAuthInterceptors(instance: AxiosInstance): void {
  instance.interceptors.request.use((config) => {
    const token = getAccessToken();
    if (token) config.headers.set("Authorization", `Bearer ${token}`);
    return config;
  });

  instance.interceptors.response.use(undefined, (error: unknown) => {
    if (isAxiosError(error) && !isCredentialRequest(error.config?.url)) {
      if (error.response?.status === 401) {
        clearSession();
        navigateTo(SIGN_IN_PATH);
      } else if (
        error.response?.status === 403 &&
        !PAGE_HANDLED_FORBIDDEN_CODES.has(
          forbiddenCode(error.response.data) ?? "",
        )
      ) {
        // Authenticated but not permitted: keep the session.
        navigateTo(NOT_AUTHORIZED_PATH);
      }
    }
    return Promise.reject(error);
  });
}

export const api = axios.create({
  baseURL: API_ORIGIN,
  timeout: 10_000,
});
installAuthInterceptors(api);

export interface HealthResponse {
  status: string;
}

export async function getHealth(): Promise<HealthResponse> {
  const { data } = await api.get<HealthResponse>("/health");
  return data;
}
