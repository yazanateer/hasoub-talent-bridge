import { type AxiosAdapter, isAxiosError } from "axios";

import { refresh } from "@/lib/auth/authApi";
import { navigateTo, SIGN_IN_PATH } from "@/lib/auth/navigation";
import { rememberReturnLocation } from "@/lib/auth/returnLocation";
import { clearSession, getTokens, setTokens } from "@/lib/auth/sessionStore";

/** Session-storage flag read once by the sign-in screen (requirement 4.4). */
export const SESSION_EXPIRED_KEY = "htb.sessionExpired";

export type RefreshOutcome = "renewed" | "rejected" | "unavailable";

let inflight: Promise<RefreshOutcome> | null = null;

/** Statuses with which identity-service refuses a renewal credential. */
const REJECTED = new Set([400, 401, 403]);

async function refreshOnce(adapter?: AxiosAdapter): Promise<RefreshOutcome> {
  // Read at call time: another tab may have rotated it (storage event).
  const stored = getTokens()?.refreshToken;
  if (!stored) return "rejected";
  try {
    const issued = await refresh(stored, adapter);
    setTokens({
      accessToken: issued.access_token,
      refreshToken: issued.refresh_token ?? stored,
    });
    return "renewed";
  } catch (error) {
    const status = isAxiosError(error) ? error.response?.status : undefined;
    return status !== undefined && REJECTED.has(status)
      ? "rejected"
      : "unavailable";
  }
}

/**
 * Joins the renewal in progress or starts one, so at most one renewal request
 * is in flight at a time (requirement 4.3, design 3.7 rules 1-2).
 */
export function renewSession(adapter?: AxiosAdapter): Promise<RefreshOutcome> {
  inflight ??= refreshOnce(adapter).finally(() => {
    inflight = null;
  });
  return inflight;
}

export function hasSessionExpiredNotice(): boolean {
  try {
    return window.sessionStorage.getItem(SESSION_EXPIRED_KEY) === "1";
  } catch {
    return false;
  }
}

export function clearSessionExpiredNotice(): void {
  try {
    window.sessionStorage.removeItem(SESSION_EXPIRED_KEY);
  } catch {
    // Nothing stored.
  }
}

/**
 * Ends the Session after a rejected renewal: remembers where the user was,
 * removes both credentials and shows sign-in with the expired notice (4.4).
 */
export function endSession(): void {
  if (typeof window !== "undefined") {
    const { pathname, search, hash } = window.location;
    rememberReturnLocation(pathname + search + hash, { force: true });
    try {
      window.sessionStorage.setItem(SESSION_EXPIRED_KEY, "1");
    } catch {
      // The notice is a courtesy; sign-in still shows.
    }
  }
  clearSession();
  navigateTo(SIGN_IN_PATH);
}
