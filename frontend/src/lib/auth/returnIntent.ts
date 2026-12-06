import {
  RETURN_STORAGE_KEY,
  isIntentTarget,
  sanitizeReturnLocation,
} from "@/lib/auth/returnLocation";

export const INTENTS = ["match_my_cv", "request_referral"] as const;
export type Intent = (typeof INTENTS)[number];
/** Session storage key holding JSON `{ intent, path }`. */
export const INTENT_STORAGE_KEY = "htb.returnIntent";

function isIntent(value: unknown): value is Intent {
  return (
    typeof value === "string" && (INTENTS as readonly string[]).includes(value)
  );
}

/**
 * Stores the path and the Intent together, replacing any earlier pair. Stores
 * neither when either is invalid. Storage errors are swallowed.
 */
export function rememberReturnTarget(path: string, intent: Intent): void {
  if (!isIntent(intent)) return;
  const safe = sanitizeReturnLocation(path);
  if (!safe || !isIntentTarget(safe, intent)) return;
  try {
    window.sessionStorage.setItem(RETURN_STORAGE_KEY, safe);
    window.sessionStorage.setItem(
      INTENT_STORAGE_KEY,
      JSON.stringify({ intent, path: safe }),
    );
  } catch {
    // Storage unavailable: the Visitor signs in without a continuation.
  }
}

/** The Intent, only if it was stored for this exact path. Does not clear it. */
export function peekIntent(path: string): Intent | null {
  let raw: string | null;
  try {
    raw = window.sessionStorage.getItem(INTENT_STORAGE_KEY);
  } catch {
    return null;
  }
  if (raw === null) return null;
  try {
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed === "object" && parsed !== null) {
      const { intent, path: storedPath } = parsed as Record<string, unknown>;
      if (isIntent(intent) && typeof storedPath === "string") {
        if (!isIntentTarget(storedPath, intent)) {
          clearIntent();
          return null;
        }
        return storedPath === path ? intent : null;
      }
    }
  } catch {
    // Unreadable JSON falls through to discard.
  }
  clearIntent();
  return null;
}

export function clearIntent(): void {
  try {
    window.sessionStorage.removeItem(INTENT_STORAGE_KEY);
  } catch {
    // Nothing stored.
  }
}
