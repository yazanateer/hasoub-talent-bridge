import axios, {
  type AxiosError,
  type AxiosInstance,
  type InternalAxiosRequestConfig,
  isAxiosError,
} from "axios";

import { NOT_AUTHORIZED_PATH, navigateTo } from "@/lib/auth/navigation";
import { endSession, renewSession } from "@/lib/auth/refresh";
import { getAccessToken } from "@/lib/auth/sessionStore";

declare module "axios" {
  interface AxiosRequestConfig {
    /** Set on the one repeat after a renewal (requirement 4.2). */
    _retried?: boolean;
    /** The access token the request was sent with. */
    _sentToken?: string | null;
  }
}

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

/**
 * A 401 on an ordinary request: renew once (single flight) and repeat the
 * request once with the new token (requirements 4.1-4.5, design 3.7).
 */
async function handleUnauthorized(
  instance: AxiosInstance,
  error: AxiosError,
  config: InternalAxiosRequestConfig,
): Promise<unknown> {
  if (config._retried) {
    endSession();
    throw error;
  }
  const current = getAccessToken();
  if (current && config._sentToken !== current) {
    // Another request already renewed the token: repeat with it.
    return instance.request({ ...config, _retried: true });
  }
  const adapter =
    typeof config.adapter === "function" ? config.adapter : undefined;
  const outcome = await renewSession(adapter);
  if (outcome === "renewed") {
    return instance.request({ ...config, _retried: true });
  }
  if (outcome === "rejected") endSession();
  // "unavailable": keep the session; the page shows its retryable error.
  throw error;
}

export function installAuthInterceptors(instance: AxiosInstance): void {
  instance.interceptors.request.use((config) => {
    const token = getAccessToken();
    config._sentToken = token;
    if (token) config.headers.set("Authorization", `Bearer ${token}`);
    return config;
  });

  instance.interceptors.response.use(undefined, (error: unknown) => {
    if (isAxiosError(error) && !isCredentialRequest(error.config?.url)) {
      if (error.response?.status === 401 && error.config) {
        return handleUnauthorized(instance, error, error.config);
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
