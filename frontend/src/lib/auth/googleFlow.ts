/**
 * The browser side of a Google sign-in between leaving for Google and coming
 * back to the callback page (google-sign-in 5.2, 5.3).
 */

const FROM_STORAGE_KEY = "htb.googleFrom";

/** Remembers the page a Google sign-in started from, to return there on a cancel (7.1). */
export function rememberGoogleStart(path: string): void {
  try {
    window.sessionStorage.setItem(FROM_STORAGE_KEY, path);
  } catch {
    // Without storage the callback falls back to the sign-in page.
  }
}

/** The page a Google sign-in started from, read once. */
export function takeGoogleStart(): string | null {
  try {
    const path = window.sessionStorage.getItem(FROM_STORAGE_KEY);
    window.sessionStorage.removeItem(FROM_STORAGE_KEY);
    return path;
  } catch {
    return null;
  }
}

/** Leaves the Platform for Google's page; a separate function so tests can replace it. */
export function leaveFor(url: string): void {
  window.location.assign(url);
}
