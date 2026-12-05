import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  createReferralRequest,
  fetchOwnReferralHistory,
  fetchOwnReferralRequest,
  fetchOwnReferralRequestForJob,
  fetchOwnReferralRequests,
} from "@/lib/referrals/referralsApi";
import type { ReferralCandidate } from "@/lib/referrals/schemas";

export const CANDIDATE_REFERRALS_QUERY_KEY = [
  "referrals",
  "candidate",
] as const;

function byJobKey(jobId: string) {
  return [...CANDIDATE_REFERRALS_QUERY_KEY, "by-job", jobId] as const;
}

/** The Candidate's own requests, most recently changed first. */
export function useCandidateReferralRequests() {
  return useInfiniteQuery({
    queryKey: [...CANDIDATE_REFERRALS_QUERY_KEY, "list"],
    queryFn: ({ pageParam }) => fetchOwnReferralRequests(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    retry: false,
  });
}

/** The Candidate's request for one job; ``null`` when there is none. */
export function useReferralRequestForJob(jobId: string | undefined) {
  return useQuery({
    queryKey: byJobKey(jobId ?? ""),
    queryFn: () => fetchOwnReferralRequestForJob(jobId!),
    enabled: Boolean(jobId),
    retry: false,
  });
}

export function useCandidateReferralRequest(requestId: string | undefined) {
  return useQuery({
    queryKey: [...CANDIDATE_REFERRALS_QUERY_KEY, "detail", requestId ?? ""],
    queryFn: () => fetchOwnReferralRequest(requestId!),
    enabled: Boolean(requestId),
    retry: false,
  });
}

export function useCandidateReferralHistory(requestId: string | undefined) {
  return useQuery({
    queryKey: [...CANDIDATE_REFERRALS_QUERY_KEY, "history", requestId ?? ""],
    queryFn: () => fetchOwnReferralHistory(requestId!),
    enabled: Boolean(requestId),
    retry: false,
  });
}

/**
 * Request a referral. On success the by-job entry holds the new request; on any
 * outcome the Candidate's referral queries refetch, so a rejected request shows
 * the server's state (12.13).
 */
export function useCreateReferralRequest() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => createReferralRequest(jobId),
    onSuccess: (request, jobId) => {
      queryClient.setQueryData<ReferralCandidate | null>(
        byJobKey(jobId),
        request,
      );
    },
    onSettled: () => {
      void queryClient.invalidateQueries({
        queryKey: CANDIDATE_REFERRALS_QUERY_KEY,
      });
    },
  });
}
