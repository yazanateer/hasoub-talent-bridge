import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  changeReferrerJobStatus,
  createReferrerJob,
  fetchReferrerJob,
  fetchReferrerJobs,
  type JobInput,
  type JobPatch,
  type JobReferrerRead,
  type JobStatus,
  updateReferrerJob,
} from "@/lib/jobs/jobsApi";

export const REFERRER_JOBS_QUERY_KEY = ["jobs", "referrer"] as const;

export function referrerJobQueryKey(jobId: string) {
  return ["jobs", "referrer", "detail", jobId] as const;
}

/** Pass ``enabled: false`` while the Referrer is not approved: no job call is made. */
export function useReferrerJobs({ enabled }: { enabled: boolean }) {
  return useInfiniteQuery({
    queryKey: [...REFERRER_JOBS_QUERY_KEY, "list"],
    queryFn: ({ pageParam }) => fetchReferrerJobs(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    enabled,
    retry: false,
  });
}

export function useReferrerJob(jobId: string | undefined) {
  return useQuery({
    queryKey: referrerJobQueryKey(jobId ?? ""),
    queryFn: () => fetchReferrerJob(jobId!),
    enabled: Boolean(jobId),
    retry: false,
  });
}

function useJobMutation<TArgs>(
  action: (args: TArgs) => Promise<JobReferrerRead>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSuccess: (job) => {
      queryClient.setQueryData(referrerJobQueryKey(job.id), job);
    },
    onSettled: () =>
      queryClient.invalidateQueries({ queryKey: REFERRER_JOBS_QUERY_KEY }),
  });
}

export function useCreateReferrerJob() {
  return useJobMutation((body: JobInput) => createReferrerJob(body));
}

export function useUpdateReferrerJob(jobId: string) {
  return useJobMutation((body: JobPatch) => updateReferrerJob(jobId, body));
}

export function useChangeReferrerJobStatus() {
  return useJobMutation(
    ({ jobId, status }: { jobId: string; status: JobStatus }) =>
      changeReferrerJobStatus(jobId, status),
  );
}
