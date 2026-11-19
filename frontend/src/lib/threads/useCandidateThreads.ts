import {
  useInfiniteQuery,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";

import {
  type CandidateThreadScope,
  fetchCandidateThread,
  listCandidateThreads,
  postCandidateMessage,
  startCandidateThread,
} from "@/lib/threads/candidateThreadsApi";
import type {
  AnyThreadMessage,
  PostMessageInput,
  StartThreadInput,
  ThreadSummary,
} from "@/lib/threads/schemas";
import { useThreadView } from "@/lib/threads/useThreadView";

function scopeKey(scope: CandidateThreadScope) {
  return scope.kind === "self" ? ["self"] : ["admin", scope.recordId];
}

export function candidateThreadsKey(scope: CandidateThreadScope) {
  return ["candidate-threads", ...scopeKey(scope)] as const;
}

export function candidateThreadKey(
  scope: CandidateThreadScope,
  threadId: string,
) {
  return ["candidate-thread", ...scopeKey(scope), threadId] as const;
}

/** The Threads of a candidate file, in server order, page by page (21.1, 22.1). */
export function useCandidateThreads(scope: CandidateThreadScope) {
  const query = useInfiniteQuery({
    queryKey: candidateThreadsKey(scope),
    queryFn: ({ pageParam }) => listCandidateThreads(scope, pageParam),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_page_token ?? undefined,
    retry: false,
  });
  const threads: ThreadSummary[] | undefined = query.data?.pages.flatMap(
    (page) => page.items,
  );
  return { query, threads };
}

/** One open Thread with polling. A Candidate loads every page; HL on request (22.4). */
export function useCandidateThread(
  scope: CandidateThreadScope,
  threadId: string,
  open = true,
) {
  return useThreadView({
    queryKey: candidateThreadKey(scope, threadId),
    fetchPage: (cursor, signal) =>
      fetchCandidateThread(scope, threadId, cursor, signal),
    autoLoadAll: scope.kind === "self",
    open,
  });
}

export function useStartCandidateThread(scope: CandidateThreadScope) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: StartThreadInput) => startCandidateThread(scope, input),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: candidateThreadsKey(scope) }),
  });
}

export function usePostCandidateMessage(
  scope: CandidateThreadScope,
  threadId: string,
  onPosted: (message: AnyThreadMessage) => void,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: PostMessageInput) =>
      postCandidateMessage(scope, threadId, input),
    onSuccess: (message) => {
      onPosted(message);
      void queryClient.invalidateQueries({
        queryKey: candidateThreadsKey(scope),
      });
    },
  });
}
