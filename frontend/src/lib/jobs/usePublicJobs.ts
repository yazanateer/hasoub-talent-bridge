import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import {
  fetchPublicJob,
  fetchPublicJobs,
  type PublicJobFilters,
} from "@/lib/jobs/publicJobsApi";

export const PUBLIC_JOBS_QUERY_KEY = ["jobs", "public"] as const;

export function usePublicJobs(filters: PublicJobFilters) {
  return useInfiniteQuery({
    queryKey: [...PUBLIC_JOBS_QUERY_KEY, "list", filters],
    queryFn: ({ pageParam }) => fetchPublicJobs(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    retry: false,
  });
}

export function usePublicJob(jobId: string | undefined) {
  return useQuery({
    queryKey: [...PUBLIC_JOBS_QUERY_KEY, "detail", jobId ?? ""],
    queryFn: () => fetchPublicJob(jobId!),
    enabled: Boolean(jobId),
    retry: false,
  });
}
