import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  fetchAdminApplication,
  fetchAdminApplications,
  overrideApplicationStatus,
} from "@/lib/applications/applicationsApi";
import type {
  AdminApplicationFilters,
  ApplicationAdminDetail,
  ApplicationStatus,
} from "@/lib/applications/schemas";

export const ADMIN_APPLICATIONS_QUERY_KEY = ["applications", "admin"] as const;

function detailKey(applicationId: string) {
  return [...ADMIN_APPLICATIONS_QUERY_KEY, "detail", applicationId] as const;
}

export function useAdminApplications(filters: AdminApplicationFilters) {
  return useInfiniteQuery({
    queryKey: [...ADMIN_APPLICATIONS_QUERY_KEY, "list", filters],
    queryFn: ({ pageParam }) => fetchAdminApplications(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    retry: false,
  });
}

export function useAdminApplication(applicationId: string | undefined) {
  return useQuery({
    queryKey: detailKey(applicationId ?? ""),
    queryFn: () => fetchAdminApplication(applicationId!),
    enabled: Boolean(applicationId),
    retry: false,
  });
}

/** HL_Admin override. Lists refresh either way; the detail is replaced on success. */
export function useOverrideStatus() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { applicationId: string; status: ApplicationStatus }) =>
      overrideApplicationStatus(input.applicationId, input.status),
    onSuccess: (detail) => {
      queryClient.setQueryData<ApplicationAdminDetail>(
        detailKey(detail.id),
        detail,
      );
    },
    onSettled: () => {
      void queryClient.invalidateQueries({
        queryKey: [...ADMIN_APPLICATIONS_QUERY_KEY, "list"],
      });
    },
  });
}
