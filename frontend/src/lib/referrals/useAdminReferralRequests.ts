import {
  keepPreviousData,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  declineReferralRequest,
  fetchAdminReferralRequest,
  fetchAdminReferralRequests,
  forwardReferralRequest,
} from "@/lib/referrals/referralsApi";
import type {
  ReferralAdminDetail,
  ReferralAdminFilters,
} from "@/lib/referrals/schemas";

export const ADMIN_REFERRALS_QUERY_KEY = ["referrals", "admin"] as const;

function detailKey(requestId: string) {
  return [...ADMIN_REFERRALS_QUERY_KEY, "detail", requestId] as const;
}

/** One page of the HL queue: the filters and the page's cursor are the key. */
export function useAdminReferralRequests(
  filters: ReferralAdminFilters,
  cursor: string | null,
) {
  return useQuery({
    queryKey: [...ADMIN_REFERRALS_QUERY_KEY, "list", filters, cursor],
    queryFn: () => fetchAdminReferralRequests(filters, cursor),
    placeholderData: keepPreviousData,
    retry: false,
  });
}

export function useAdminReferralRequest(requestId: string | undefined) {
  return useQuery({
    queryKey: detailKey(requestId ?? ""),
    queryFn: () => fetchAdminReferralRequest(requestId!),
    enabled: Boolean(requestId),
    retry: false,
  });
}

function useAdminAction(
  action: (requestId: string) => Promise<ReferralAdminDetail>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (requestId: string) => action(requestId),
    onSuccess: (detail) => {
      queryClient.setQueryData<ReferralAdminDetail>(
        detailKey(detail.id),
        detail,
      );
    },
    // Success or rejection: the queue and the request reload, so the shown status
    // is the server's (12.13).
    onSettled: () => {
      void queryClient.invalidateQueries({
        queryKey: ADMIN_REFERRALS_QUERY_KEY,
      });
    },
  });
}

export function useForwardReferralRequest() {
  return useAdminAction(forwardReferralRequest);
}

export function useDeclineReferralRequest() {
  return useAdminAction(declineReferralRequest);
}
