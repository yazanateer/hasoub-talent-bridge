import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  approveReferrer,
  declineReferrer,
  fetchApprovalQueue,
} from "@/lib/referrers/referrersApi";

export const APPROVAL_QUEUE_QUERY_KEY = ["referrers", "queue"] as const;

export function useApprovalQueue() {
  return useQuery({
    queryKey: APPROVAL_QUEUE_QUERY_KEY,
    queryFn: fetchApprovalQueue,
  });
}

export function useApproveReferrer() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (accountId: string) => approveReferrer(accountId),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: APPROVAL_QUEUE_QUERY_KEY }),
  });
}

export function useDeclineReferrer() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({
      accountId,
      message,
    }: {
      accountId: string;
      message: string;
    }) => declineReferrer(accountId, message),
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: APPROVAL_QUEUE_QUERY_KEY }),
  });
}
