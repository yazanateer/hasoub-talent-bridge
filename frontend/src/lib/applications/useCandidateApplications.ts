import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import {
  applyToJob,
  fetchOwnApplicationForJob,
  fetchOwnApplications,
  reportOwnStatus,
} from "@/lib/applications/applicationsApi";
import { isConflict } from "@/lib/applications/errors";
import type {
  ApplicationCandidate,
  ApplicationStatus,
} from "@/lib/applications/schemas";

export const CANDIDATE_APPLICATIONS_QUERY_KEY = [
  "applications",
  "candidate",
] as const;

function byJobKey(jobId: string) {
  return [...CANDIDATE_APPLICATIONS_QUERY_KEY, "by-job", jobId] as const;
}

/** The Candidate's own applications, most recently changed first. */
export function useCandidateApplications() {
  return useInfiniteQuery({
    queryKey: [...CANDIDATE_APPLICATIONS_QUERY_KEY, "list"],
    queryFn: ({ pageParam }) => fetchOwnApplications(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    retry: false,
  });
}

/** The Candidate's application for one job; ``null`` when there is none. */
export function useApplicationForJob(jobId: string | undefined) {
  return useQuery({
    queryKey: byJobKey(jobId ?? ""),
    queryFn: () => fetchOwnApplicationForJob(jobId!),
    enabled: Boolean(jobId),
    retry: false,
  });
}

/** Apply to a job. On success the by-job entry holds the new application. */
export function useApply() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (jobId: string) => applyToJob(jobId),
    onSuccess: (result, jobId) => {
      queryClient.setQueryData<ApplicationCandidate | null>(
        byJobKey(jobId),
        result.application,
      );
      void queryClient.invalidateQueries({
        queryKey: [...CANDIDATE_APPLICATIONS_QUERY_KEY, "list"],
      });
    },
    onError: (error) => {
      if (isConflict(error)) {
        void queryClient.invalidateQueries({
          queryKey: CANDIDATE_APPLICATIONS_QUERY_KEY,
        });
      }
    },
  });
}

/**
 * Self-report a status. A rejected change (409) invalidates the candidate's
 * application queries, so the displayed status refreshes (14.8).
 */
export function useChangeStatus() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (input: { applicationId: string; status: ApplicationStatus }) =>
      reportOwnStatus(input.applicationId, input.status),
    onSuccess: (application) => {
      queryClient.setQueryData<ApplicationCandidate | null>(
        byJobKey(application.job_id),
        application,
      );
      void queryClient.invalidateQueries({
        queryKey: [...CANDIDATE_APPLICATIONS_QUERY_KEY, "list"],
      });
    },
    onError: (error) => {
      if (isConflict(error)) {
        void queryClient.invalidateQueries({
          queryKey: CANDIDATE_APPLICATIONS_QUERY_KEY,
        });
      }
    },
  });
}
