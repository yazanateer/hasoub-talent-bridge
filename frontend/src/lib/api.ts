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
      } else if (error.response?.status === 403) {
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
