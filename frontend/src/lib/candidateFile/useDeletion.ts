import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  cancelDeletion,
  type DeletionStatus,
  fetchDeletionRequests,
  fulfilDeletion,
  requestDeletion,
  retryDeletion,
} from "@/lib/candidateFile/candidateFileApi";
import { OWN_FILE_QUERY_KEY } from "@/lib/candidateFile/useCandidateFile";

const DELETION_REQUESTS_KEY = ["candidate-file", "deletion-requests"] as const;

export function useRequestDeletion() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: requestDeletion,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: OWN_FILE_QUERY_KEY }),
  });
}

export function useCancelDeletion() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: cancelDeletion,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: OWN_FILE_QUERY_KEY }),
  });
}

export function useDeletionRequests(status: DeletionStatus | null) {
  return useQuery({
    queryKey: [...DELETION_REQUESTS_KEY, status ?? "all"],
    queryFn: () => fetchDeletionRequests(status),
    retry: false,
  });
}

function useAdminDeletionAction(
  action: (requestId: string) => Promise<unknown>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: action,
    // Refresh the list whether the action succeeded or left a retryable status.
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: DELETION_REQUESTS_KEY }),
  });
}

export function useFulfilDeletion() {
  return useAdminDeletionAction(fulfilDeletion);
}

export function useRetryDeletion() {
  return useAdminDeletionAction(retryDeletion);
}
