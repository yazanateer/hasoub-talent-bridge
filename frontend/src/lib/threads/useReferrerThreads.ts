import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";

import {
  fetchReferrerThread,
  listReferrerThreads,
  listThreadEvents,
  postReferrerMessage,
  type ReferrerThreadAnchor,
  type ReferrerThreadViewer,
  startReferrerThread,
} from "@/lib/threads/referrerThreadsApi";
import type {
  AnyThreadMessage,
  PostMessageInput,
  StartThreadInput,
  ThreadEvent,
  ThreadSummary,
} from "@/lib/threads/schemas";
import { useThreadView } from "@/lib/threads/useThreadView";

function anchorKey(anchor: ReferrerThreadAnchor): string[] {
  switch (anchor.kind) {
    case "own":
      return ["own"];
    case "ownJob":
      return ["ownJob", anchor.jobId];
    case "adminAccount":
      return ["adminAccount", anchor.accountId];
    case "adminJob":
      return ["adminJob", anchor.jobId];
  }
}

export const REFERRER_THREADS_KEY = ["referrer-threads"] as const;

export function referrerThreadsKey(anchor: ReferrerThreadAnchor) {
  return [...REFERRER_THREADS_KEY, ...anchorKey(anchor)] as const;
}

export function referrerThreadKey(
  viewer: ReferrerThreadViewer,
  threadId: string,
) {
  return ["referrer-thread", viewer, threadId] as const;
}

/** Threads on an anchor, in server order (22.3, 23.1, 23.2). */
export function useReferrerThreads(anchor: ReferrerThreadAnchor) {
  const query = useInfiniteQuery({
    queryKey: referrerThreadsKey(anchor),
    queryFn: ({ pageParam }) => listReferrerThreads(anchor, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_page_token ?? undefined,
    retry: false,
  });
  const threads: ThreadSummary[] | undefined = query.data?.pages.flatMap(
    (page) => page.items,
  );
  return { query, threads };
}

/** One open Thread with polling; a Referrer loads every page, HL on request. */
export function useReferrerThread(
  viewer: ReferrerThreadViewer,
  threadId: string,
  open = true,
) {
  return useThreadView({
    queryKey: referrerThreadKey(viewer, threadId),
    fetchPage: (cursor, signal) =>
      fetchReferrerThread(viewer, threadId, cursor, signal),
    autoLoadAll: viewer === "referrer",
    open,
  });
}

export function useStartReferrerThread(anchor: ReferrerThreadAnchor) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: StartThreadInput) => startReferrerThread(anchor, input),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: REFERRER_THREADS_KEY }),
  });
}

export function usePostReferrerMessage(
  viewer: ReferrerThreadViewer,
  threadId: string,
  onPosted: (message: AnyThreadMessage) => void,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: PostMessageInput) =>
      postReferrerMessage(viewer, threadId, input),
    onSuccess: (message) => {
      onPosted(message);
      void queryClient.invalidateQueries({ queryKey: REFERRER_THREADS_KEY });
    },
  });
}

/** HL only: the Thread_Event log, page by page (13.5). */
export function useThreadEvents(threadId: string) {
  const query = useInfiniteQuery({
    queryKey: ["referrer-thread-events", threadId],
    queryFn: ({ pageParam }) => listThreadEvents(threadId, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_page_token ?? undefined,
    retry: false,
  });
  const events: ThreadEvent[] | undefined = query.data?.pages.flatMap(
    (page) => page.items,
  );
  return { query, events };
}
