import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  approveCandidate,
  type CandidateRecordAdmin,
  declineCandidate,
  fetchCandidateAdmin,
  fetchReviewQueue,
  moveToReview,
} from "@/lib/candidates/adminApi";

export const REVIEW_QUEUE_QUERY_KEY = ["candidates", "review-queue"] as const;

export function adminRecordQueryKey(recordId: string) {
  return ["candidates", "admin", recordId] as const;
}

export function useReviewQueue() {
  return useQuery({
    queryKey: REVIEW_QUEUE_QUERY_KEY,
    queryFn: fetchReviewQueue,
  });
}

export function useCandidateRecordAdmin(
  recordId: string,
  { staleTime }: { staleTime?: number } = {},
) {
  return useQuery({
    queryKey: adminRecordQueryKey(recordId),
    queryFn: () => fetchCandidateAdmin(recordId),
    retry: false,
    staleTime,
  });
}

/** Every review action returns the updated record; refresh the queue as well. */
function useReviewAction<TArgs>(
  recordId: string,
  action: (args: TArgs) => Promise<CandidateRecordAdmin>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSuccess: (record) => {
      queryClient.setQueryData(adminRecordQueryKey(recordId), record);
      void queryClient.invalidateQueries({ queryKey: REVIEW_QUEUE_QUERY_KEY });
    },
  });
}

export function useMoveToReview(recordId: string) {
  return useReviewAction(recordId, () => moveToReview(recordId));
}

export function useApprove(recordId: string) {
  return useReviewAction(recordId, () => approveCandidate(recordId));
}

export function useDecline(recordId: string) {
  return useReviewAction(recordId, (message: string) =>
    declineCandidate(recordId, message),
  );
}
