import {
  type InfiniteData,
  type QueryKey,
  useInfiniteQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useCallback, useEffect, useMemo } from "react";

import { pollIntervalMs } from "@/lib/threads/config";
import type { AnyThreadMessage } from "@/lib/threads/schemas";
import { appendNew, useThreadPolling } from "@/lib/threads/useThreadPolling";

/** One page of a Thread as both services return it. */
export interface ThreadViewPage<S, M extends AnyThreadMessage> {
  thread: S;
  messages: M[];
  cursor?: string | null;
  next_cursor?: string | null;
}

interface ThreadViewOptions<S, M extends AnyThreadMessage> {
  queryKey: QueryKey;
  fetchPage: (
    cursor: string | undefined,
    signal?: AbortSignal,
  ) => Promise<ThreadViewPage<S, M>>;
  /** Load every following page automatically (Candidate, Referrer: 21.2). */
  autoLoadAll: boolean;
  /** False once the Thread view is closed: stops polling (21.6). */
  open?: boolean;
}

/**
 * A Thread's Messages as one TanStack infinite query: the first page, every
 * following page (automatically or on request, 21.2, 22.4), then polls after the
 * last cursor each Poll_Interval (21.5). Poll results and the author's own posts
 * are appended into the same cache entry, so server state lives only in Query.
 */
export function useThreadView<S, M extends AnyThreadMessage>({
  queryKey,
  fetchPage,
  autoLoadAll,
  open = true,
}: ThreadViewOptions<S, M>) {
  const queryClient = useQueryClient();
  const query = useInfiniteQuery({
    queryKey,
    queryFn: ({ pageParam, signal }) => fetchPage(pageParam, signal),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
    retry: false,
  });
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = query;

  useEffect(() => {
    if (autoLoadAll && hasNextPage && !isFetchingNextPage) {
      void fetchNextPage();
    }
  }, [autoLoadAll, hasNextPage, isFetchingNextPage, fetchNextPage]);

  const pages = query.data?.pages;
  const messages = useMemo(
    () =>
      (pages ?? []).reduce<M[]>(
        (all, page) => appendNew(all, page.messages),
        [],
      ),
    [pages],
  );
  const lastCursor = pages?.[pages.length - 1]?.cursor ?? null;

  const append = useCallback(
    (page: ThreadViewPage<S, M>) => {
      queryClient.setQueryData<
        InfiniteData<ThreadViewPage<S, M>, string | undefined>
      >(queryKey, (data) =>
        data
          ? {
              pages: [...data.pages, { ...page, next_cursor: null }],
              pageParams: [...data.pageParams, page.cursor ?? undefined],
            }
          : data,
      );
    },
    [queryClient, queryKey],
  );

  const thread = pages?.[0]?.thread;
  const { pollFailed } = useThreadPolling<M>({
    enabled: open && query.isSuccess && !hasNextPage,
    cursor: lastCursor,
    fetchAfter: async (cursor, signal) => {
      const page = await fetchPage(cursor, signal);
      return { messages: page.messages, cursor: page.cursor };
    },
    onResult: (result) => {
      if (result.messages.length === 0 || thread === undefined) return;
      append({ thread, messages: result.messages, cursor: result.cursor });
    },
    intervalMs: pollIntervalMs(),
  });

  /** Shows the author's own created Message at its position without a reload (21.11). */
  const addPosted = useCallback(
    (message: M) => {
      if (thread === undefined) return;
      append({ thread, messages: [message], cursor: lastCursor });
    },
    [append, thread, lastCursor],
  );

  return { query, thread, messages, pollFailed, addPosted };
}
