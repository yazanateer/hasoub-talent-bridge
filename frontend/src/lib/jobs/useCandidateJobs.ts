import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import {
  type CandidateJobFilters,
  fetchCandidateJob,
  fetchCandidateJobs,
} from "@/lib/jobs/jobsApi";

export const CANDIDATE_JOBS_QUERY_KEY = ["jobs", "candidate"] as const;

export function useCandidateJobs(filters: CandidateJobFilters) {
  return useInfiniteQuery({
    queryKey: [...CANDIDATE_JOBS_QUERY_KEY, "list", filters],
    queryFn: ({ pageParam }) => fetchCandidateJobs(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    retry: false,
  });
}

export function useCandidateJob(jobId: string | undefined) {
  return useQuery({
    queryKey: [...CANDIDATE_JOBS_QUERY_KEY, "detail", jobId ?? ""],
    queryFn: () => fetchCandidateJob(jobId!),
    enabled: Boolean(jobId),
    retry: false,
  });
}
