import type { Role } from "@/lib/auth/authApi";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import {
  FORGOT_PASSWORD_PATH,
  GOOGLE_CALLBACK_PATH,
  GOOGLE_ROLE_PATH,
  REGISTER_PATH,
  RESET_PASSWORD_PATH,
  VERIFY_EMAIL_PATH,
} from "@/lib/auth/paths";
import { clearIntent, type Intent } from "@/lib/auth/returnIntent";
import { CANDIDATE_CV_PATH } from "@/lib/candidates/paths";
import { candidateJobPath } from "@/lib/jobs/paths";
import { canAccess, landingPath } from "@/lib/routes/access";

export const RETURN_STORAGE_KEY = "htb.returnTo";
const MAX_LENGTH = 2048;
const AUTH_SCREENS = new Set([
  SIGN_IN_PATH,
  REGISTER_PATH,
  VERIFY_EMAIL_PATH,
  FORGOT_PASSWORD_PATH,
  RESET_PASSWORD_PATH,
  GOOGLE_CALLBACK_PATH,
  GOOGLE_ROLE_PATH,
]);

/**
 * Accepts only a same-origin absolute path (single leading "/", no scheme, no
 * "//" or "/\" prefix, at most 2048 characters) that is not an
 * authentication screen (design 3.7). Anything else is null.
 */
export function sanitizeReturnLocation(raw: unknown): string | null {
  if (typeof raw !== "string") return null;
  if (raw.length === 0 || raw.length > MAX_LENGTH) return null;
  if (!raw.startsWith("/")) return null;
  if (raw.startsWith("//") || raw.startsWith("/\\")) return null;
  // Control characters and backslashes could be normalised into a new origin.
  for (const char of raw) {
    const code = char.charCodeAt(0);
    if (code < 0x20 || code === 0x7f || char === "\\") return null;
  }
  const pathname = raw.split(/[?#]/)[0] ?? raw;
  if (/^\/[a-z][a-z0-9+.-]*:/i.test(pathname)) return null;
  if (AUTH_SCREENS.has(pathname.replace(/\/+$/, "") || "/")) return null;
  return raw;
}

const CANDIDATE_JOB_PATTERN = /^\/candidate\/jobs\/[A-Za-z0-9_-]+$/;

/**
 * Allow-list for Intent targets: the CV page for `match_my_cv`, one candidate
 * job page for `request_referral`. Nothing else is ever held with an Intent.
 */
export function isIntentTarget(path: string, intent: Intent): boolean {
  if (intent === "match_my_cv") return path === CANDIDATE_CV_PATH;
  return (
    CANDIDATE_JOB_PATTERN.test(path) &&
    path === candidateJobPath(path.slice("/candidate/jobs/".length))
  );
}

// After an explicit sign-out the next sign-in starts on the landing page; the
// gate's redirect must not remember the page the user just left.
let suppressed = false;

/** Called on explicit sign-out (true) and after a successful sign-in (false). */
export function suppressReturnLocation(value: boolean): void {
  suppressed = value;
  if (value) {
    try {
      window.sessionStorage.removeItem(RETURN_STORAGE_KEY);
    } catch {
      // Nothing stored.
    }
    clearIntent();
  }
}

export function rememberReturnLocation(
  location: string,
  { force = false }: { force?: boolean } = {},
): void {
  if (suppressed && !force) return;
  const safe = sanitizeReturnLocation(location);
  if (!safe) return;
  try {
    window.sessionStorage.setItem(RETURN_STORAGE_KEY, safe);
  } catch {
    // Storage unavailable: fall back to the landing page after sign-in.
  }
}

/** Reads and removes the stored location. */
export function takeReturnLocation(): string | null {
  try {
    const stored = window.sessionStorage.getItem(RETURN_STORAGE_KEY);
    window.sessionStorage.removeItem(RETURN_STORAGE_KEY);
    return sanitizeReturnLocation(stored);
  } catch {
    return null;
  }
}

/** Reads the stored location without removing it. */
export function peekReturnLocation(): string | null {
  try {
    return sanitizeReturnLocation(
      window.sessionStorage.getItem(RETURN_STORAGE_KEY),
    );
  } catch {
    return null;
  }
}

/**
 * Where to go after sign-in: the stored location when the Role may open it,
 * otherwise the Role's landing page (requirements 4.7, 4.8).
 */
export function postSignInDestination(
  role: Role,
  stored: string | null | undefined,
): string {
  const safe = sanitizeReturnLocation(stored);
  return safe && canAccess(role, safe) ? safe : landingPath(role);
}
