import { isAxiosError } from "axios";

import { api } from "@/lib/api";
import {
  type SelfServiceRole,
  type TokenResponse,
  errorCode,
} from "@/lib/auth/authApi";

/**
 * Sign in with Google (google-sign-in). The browser binding cookie that
 * identity-service sets on `start` is HttpOnly and travels on its own, because
 * the Frontend reaches the API through the same origin.
 */

const AUTH = "/identity/auth";

export interface AuthOptions {
  google: boolean;
}

export type GoogleIntent = "sign_in" | "sign_up" | "link";

export interface GoogleStartInput {
  intent: GoogleIntent;
  role?: SelfServiceRole;
  return_to?: string;
}

export interface GoogleOutcome {
  outcome: "session" | "choose_role" | "linked";
  token: TokenResponse | null;
  new_account: boolean;
  return_to: string | null;
  ticket: string | null;
  /** Google's display name, offered to prefill a new registration form. */
  name: string | null;
}

export interface SignInMethods {
  /** Email and password: false for an Account created with Google. */
  email: boolean;
  google: boolean;
}

export async function fetchAuthOptions(): Promise<AuthOptions> {
  const { data } = await api.get<AuthOptions>(`${AUTH}/options`);
  return data;
}

/** Opens an attempt; the caller sends the browser to the returned URL. */
export async function startGoogle(
  input: GoogleStartInput,
): Promise<{ authorization_url: string }> {
  const { data } = await api.post<{ authorization_url: string }>(
    `${AUTH}/google/start`,
    input,
  );
  return data;
}

export async function completeGoogle(input: {
  code: string;
  state: string;
}): Promise<GoogleOutcome> {
  const { data } = await api.post<GoogleOutcome>(
    `${AUTH}/google/complete`,
    input,
    { timeout: 20_000 },
  );
  return data;
}

export async function chooseGoogleRole(input: {
  ticket: string;
  role: SelfServiceRole;
}): Promise<GoogleOutcome> {
  const { data } = await api.post<GoogleOutcome>(`${AUTH}/google/role`, input);
  return data;
}

export async function fetchSignInMethods(): Promise<SignInMethods> {
  const { data } = await api.get<SignInMethods>(`${AUTH}/sign-in-methods`);
  return data;
}

export async function unlinkGoogle(): Promise<void> {
  await api.delete(`${AUTH}/google/link`);
}

/**
 * The message key for a failed Google request: plain words, never a code or
 * technical text (requirement 7.4). Every refusal of the sign-in itself shares
 * one message, so the page never tells which check failed (7.3).
 */
export function googleErrorKey(error: unknown): string {
  if (!isAxiosError(error) || !error.response) return "auth.errors.generic";
  switch (errorCode(error)) {
    case "google_unavailable":
      return "auth.google.unavailable";
    case "link_required":
      return "auth.google.linkRequired";
    case "password_required":
      return "auth.google.passwordRequired";
    default:
      return "auth.google.failed";
  }
}
