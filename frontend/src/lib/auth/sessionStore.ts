const ACCESS_KEY = "htb.accessToken";
const REFRESH_KEY = "htb.refreshToken";

export interface StoredTokens {
  accessToken: string;
  refreshToken: string | null;
}

type Listener = () => void;
const listeners = new Set<Listener>();

function read(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // Storage unavailable (private mode): the session lasts for this page only.
  }
}

let snapshot: StoredTokens | null = load();

function load(): StoredTokens | null {
  const accessToken = read(ACCESS_KEY);
  return accessToken ? { accessToken, refreshToken: read(REFRESH_KEY) } : null;
}

function emit(): void {
  for (const listener of listeners) listener();
}

export function getTokens(): StoredTokens | null {
  return snapshot;
}

export function getAccessToken(): string | null {
  return snapshot?.accessToken ?? null;
}

export function setTokens(tokens: StoredTokens): void {
  write(ACCESS_KEY, tokens.accessToken);
  write(REFRESH_KEY, tokens.refreshToken);
  snapshot = { ...tokens };
  emit();
}

export function clearSession(): void {
  write(ACCESS_KEY, null);
  write(REFRESH_KEY, null);
  snapshot = null;
  emit();
}

export function subscribe(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

// Adopt tokens rotated by another tab instead of renewing with a revoked one
// (design 3.7 rule 6).
if (typeof window !== "undefined") {
  window.addEventListener("storage", (event) => {
    if (
      event.key !== null &&
      event.key !== ACCESS_KEY &&
      event.key !== REFRESH_KEY
    ) {
      return;
    }
    snapshot = load();
    emit();
  });
}
