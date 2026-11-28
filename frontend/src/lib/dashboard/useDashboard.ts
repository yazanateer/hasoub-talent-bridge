import { useInfiniteQuery, useQueries, useQuery } from "@tanstack/react-query";

import {
  fetchAccount,
  fetchApplicationAttention,
  fetchApplicationStatusCounts,
  fetchCandidateAnalytics,
  fetchInactiveCandidates,
  fetchJobAttention,
  fetchJobsOverview,
  fetchPipelineCounts,
  fetchPipelinePage,
  fetchReferralRanking,
  fetchRegisteredQueue,
  fetchToday,
  type JobsOverviewFilters,
  type PipelineFilters,
} from "@/lib/dashboard/dashboardApi";
import type { JobAttentionRule } from "@/lib/dashboard/types";

/**
 * One query per dashboard part, each failing on its own (requirement 7.6).
 * Read-only: this module has no mutation (1.6, 2.9, 4.8). Every query
 * refetches when the window regains focus, so a returning admin sees fresh
 * figures (2.8).
 */
export const DASHBOARD_QUERY_KEY = ["dashboard"] as const;

const common = { retry: false, refetchOnWindowFocus: true } as const;

export function useRegisteredQueue() {
  return useQuery({
    ...common,
    queryKey: [...DASHBOARD_QUERY_KEY, "queue", "registered"],
    queryFn: fetchRegisteredQueue,
  });
}

export function useInactiveCandidates() {
  return useQuery({
    ...common,
    queryKey: [...DASHBOARD_QUERY_KEY, "attention", "candidates"],
    queryFn: fetchInactiveCandidates,
  });
}

export function useApplicationAttention() {
  return useQuery({
    ...common,
    queryKey: [...DASHBOARD_QUERY_KEY, "attention", "applications"],
    queryFn: fetchApplicationAttention,
  });
}

export function useJobAttention(rule: JobAttentionRule) {
  return useQuery({
    ...common,
    queryKey: [...DASHBOARD_QUERY_KEY, "attention", "jobs", rule],
    queryFn: () => fetchJobAttention(rule),
  });
}

export function useToday() {
  return useQuery({
    ...common,
    queryKey: [...DASHBOARD_QUERY_KEY, "today"],
    queryFn: fetchToday,
  });
}

export function usePipelineCounts(filters: PipelineFilters) {
  return useQuery({
    ...common,
    queryKey: [
      ...DASHBOARD_QUERY_KEY,
      "pipeline",
      "counts",
      filters.q ?? "",
      Boolean(filters.include_declined),
    ],
    queryFn: () => fetchPipelineCounts(filters),
  });
}

export function usePipelinePage(filters: PipelineFilters) {
  return useInfiniteQuery({
    ...common,
    queryKey: [...DASHBOARD_QUERY_KEY, "pipeline", "page", filters],
    queryFn: ({ pageParam }) => fetchPipelinePage(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
}

export function useJobsOverview(filters: JobsOverviewFilters) {
  return useQuery({
    ...common,
    queryKey: [...DASHBOARD_QUERY_KEY, "jobs", filters],
    queryFn: () => fetchJobsOverview(filters),
  });
}

export function useCandidateAnalytics(from: string, to: string) {
  return useQuery({
    ...common,
    queryKey: [...DASHBOARD_QUERY_KEY, "analytics", "candidates", from, to],
    queryFn: () => fetchCandidateAnalytics(from, to),
  });
}

export function useApplicationStatusCounts() {
  return useQuery({
    ...common,
    queryKey: [...DASHBOARD_QUERY_KEY, "analytics", "applications"],
    queryFn: fetchApplicationStatusCounts,
  });
}

export function useReferralRanking() {
  return useQuery({
    ...common,
    queryKey: [...DASHBOARD_QUERY_KEY, "analytics", "referral-jobs"],
    queryFn: fetchReferralRanking,
  });
}

/** Owner emails for the Today list, one cached read per distinct owner. */
export function useOwnerEmails(
  accountIds: readonly string[],
): Map<string, string> {
  const unique = [...new Set(accountIds)];
  const results = useQueries({
    queries: unique.map((id) => ({
      queryKey: ["identity", "account", id],
      queryFn: () => fetchAccount(id),
      retry: false,
      staleTime: 10 * 60_000,
    })),
  });
  const emails = new Map<string, string>();
  results.forEach((result, index) => {
    if (result.data) emails.set(unique[index]!, result.data.email);
  });
  return emails;
}
