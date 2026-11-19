import { useEffect, useRef, useState } from "react";

import { stopsPolling } from "@/lib/threads/errors";

export interface PollResult<M> {
  messages: M[];
  /** The cursor to send next: the last Message returned, or the one sent. */
  cursor?: string | null;
}

interface ThreadPollingOptions<M> {
  /** Poll only while the Thread view is open and loaded. */
  enabled: boolean;
  /** The last known Message_Cursor; polling waits until there is one. */
  cursor: string | null | undefined;
  fetchAfter: (cursor: string, signal: AbortSignal) => Promise<PollResult<M>>;
  /** Receives each successful poll's Messages (possibly none) and next cursor. */
  onResult: (result: PollResult<M>) => void;
  intervalMs: number;
}

/**
 * Requests the Messages after the last known cursor once every Poll_Interval,
 * each request starting one interval after the previous one completed (threads
 * 21.5). Unmounting, closing the Thread (``enabled`` false) or a session or
 * access failure stops it and aborts any request in flight (21.6, 24.5, 24.6).
 * A failed poll keeps what is displayed, reports ``pollFailed`` and retries at
 * the next interval (21.10). Plain HTTP only: no WebSocket or SSE (24.8).
 */
export function useThreadPolling<M>({
  enabled,
  cursor,
  fetchAfter,
  onResult,
  intervalMs,
}: ThreadPollingOptions<M>): { pollFailed: boolean } {
  const [pollFailed, setPollFailed] = useState(false);
  const latest = useRef({ cursor, fetchAfter, onResult });
  useEffect(() => {
    latest.current = { cursor, fetchAfter, onResult };
  });
  const hasCursor = Boolean(cursor);

  useEffect(() => {
    if (!enabled || !hasCursor) return;
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let controller: AbortController | undefined;

    const schedule = () => {
      if (!stopped) timer = setTimeout(tick, intervalMs);
    };
    const tick = async () => {
      const current = latest.current.cursor;
      if (stopped || !current) return;
      controller = new AbortController();
      try {
        const result = await latest.current.fetchAfter(
          current,
          controller.signal,
        );
        if (stopped) return;
        setPollFailed(false);
        latest.current.onResult(result);
        schedule();
      } catch (error) {
        if (stopped) return;
        if (stopsPolling(error)) {
          stopped = true;
          return;
        }
        setPollFailed(true);
        schedule();
      }
    };

    schedule();
    return () => {
      stopped = true;
      if (timer !== undefined) clearTimeout(timer);
      controller?.abort();
    };
  }, [enabled, hasCursor, intervalMs]);

  return { pollFailed };
}

/** Appends only Messages not yet displayed, keeping position order (21.5). */
export function appendNew<M extends { position: number }>(
  existing: readonly M[],
  incoming: readonly M[],
): M[] {
  const last = existing.length ? existing[existing.length - 1].position : 0;
  const fresh = incoming
    .filter((message) => message.position > last)
    .sort((a, b) => a.position - b.position);
  return fresh.length ? [...existing, ...fresh] : [...existing];
}
