import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  fetchReferrerReferralRequest,
  fetchReferrerReferralRequests,
  respondToReferralRequest,
} from "@/lib/referrals/referralsApi";
import type {
  ReferralOutcome,
  ReferralReferrer,
  ReferralStatus,
} from "@/lib/referrals/schemas";

export const REFERRER_REFERRALS_QUERY_KEY = ["referrals", "referrer"] as const;

function detailKey(requestId: string) {
  return [...REFERRER_REFERRALS_QUERY_KEY, "detail", requestId] as const;
}

/** The Referrer's Forwarded_Requests, newest forward first. */
export function useReferrerReferralRequests(status?: ReferralStatus) {
  return useInfiniteQuery({
    queryKey: [...REFERRER_REFERRALS_QUERY_KEY, "list", status ?? null],
    queryFn: ({ pageParam }) =>
      fetchReferrerReferralRequests(status, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    retry: false,
  });
}

export function useReferrerReferralRequest(requestId: string | undefined) {
  return useQuery({
    queryKey: detailKey(requestId ?? ""),
    queryFn: () => fetchReferrerReferralRequest(requestId!),
    enabled: Boolean(requestId),
    retry: false,
  });
}

/** Mark as referred or decline; the request reloads on any outcome (12.13). */
export function useRespondToReferralRequest() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { requestId: string; outcome: ReferralOutcome }) =>
      respondToReferralRequest(input.requestId, input.outcome),
    onSuccess: (request) => {
      queryClient.setQueryData<ReferralReferrer>(
        detailKey(request.id),
        request,
      );
    },
    onSettled: () => {
      void queryClient.invalidateQueries({
        queryKey: REFERRER_REFERRALS_QUERY_KEY,
      });
    },
  });
}
