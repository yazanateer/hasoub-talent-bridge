import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  type AdminJobFilters,
  changeAdminJobStatus,
  createAdminJob,
  fetchAdminJob,
  fetchAdminJobs,
  type JobAdminDetail,
  type JobInput,
  type JobPatch,
  type JobStatus,
  updateAdminJob,
} from "@/lib/jobs/jobsApi";

export const ADMIN_JOBS_QUERY_KEY = ["jobs", "admin"] as const;

export function adminJobQueryKey(jobId: string) {
  return ["jobs", "admin", "detail", jobId] as const;
}

/** Cursor-paged list: ``fetchNextPage`` follows ``next_cursor``. */
export function useAdminJobs(filters: AdminJobFilters) {
  return useInfiniteQuery({
    queryKey: [...ADMIN_JOBS_QUERY_KEY, "list", filters],
    queryFn: ({ pageParam }) => fetchAdminJobs(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
}

export function useAdminJob(jobId: string | undefined) {
  return useQuery({
    queryKey: adminJobQueryKey(jobId ?? ""),
    queryFn: () => fetchAdminJob(jobId!),
    enabled: Boolean(jobId),
    retry: false,
  });
}

function useJobMutation<TArgs>(
  action: (args: TArgs) => Promise<JobAdminDetail>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSuccess: (job) => {
      queryClient.setQueryData(adminJobQueryKey(job.id), job);
    },
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: ADMIN_JOBS_QUERY_KEY }),
  });
}

export function useCreateAdminJob() {
  return useJobMutation((body: JobInput) => createAdminJob(body));
}

export function useUpdateAdminJob(jobId: string) {
  return useJobMutation((body: JobPatch) => updateAdminJob(jobId, body));
}

export function useChangeAdminJobStatus() {
  return useJobMutation(
    ({ jobId, status }: { jobId: string; status: JobStatus }) =>
      changeAdminJobStatus(jobId, status),
  );
}
