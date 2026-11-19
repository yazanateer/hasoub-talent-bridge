import { useRef } from "react";

function newKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

/**
 * Post_Key per send (threads 21.4). A resend of unchanged text after a failure
 * reuses the failed attempt's key, so the server resolves it to at most one
 * Message; changed text, or a send after success, gets a new key.
 */
export function usePostKey(): {
  keyFor: (fingerprint: string) => string;
  succeeded: () => void;
} {
  const last = useRef<{ fingerprint: string; key: string } | null>(null);
  return {
    keyFor(fingerprint: string) {
      if (last.current?.fingerprint !== fingerprint) {
        last.current = { fingerprint, key: newKey() };
      }
      return last.current.key;
    },
    succeeded() {
      last.current = null;
    },
  };
}
