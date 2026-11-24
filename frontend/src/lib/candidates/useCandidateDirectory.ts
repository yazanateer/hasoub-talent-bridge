import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import type { Role } from "@/lib/auth/authApi";
import {
  type CandidateListFilters,
  fetchCandidatePage,
  fetchRegisteredCount,
} from "@/lib/candidates/adminApi";

export const CANDIDATE_LIST_QUERY_ROOT = [
  "candidates",
  "admin",
  "list",
] as const;
export const NEW_REGISTRATIONS_COUNT_QUERY_KEY = [
  "candidates",
  "admin",
  "count",
  "Registered",
] as const;

/** Badge refresh interval (design 3.8). */
export const NEW_REGISTRATIONS_POLL_MS = 60_000;

export function candidateListQueryKey(filters: CandidateListFilters) {
  return [
    ...CANDIDATE_LIST_QUERY_ROOT,
    { state: filters.state ?? null, q: filters.q ?? null },
  ] as const;
}

/** Pages of 25 Candidate_Records for the given filters ("Load more"). */
export function useCandidatePage(filters: CandidateListFilters) {
  return useInfiniteQuery({
    queryKey: candidateListQueryKey(filters),
    queryFn: ({ pageParam }) =>
      fetchCandidatePage({ ...filters, cursor: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
}

/** Count of Registered records for the navigation badge, HL_Admin only. */
export function useNewRegistrationsCount(role: Role | undefined) {
  return useQuery({
    queryKey: NEW_REGISTRATIONS_COUNT_QUERY_KEY,
    queryFn: fetchRegisteredCount,
    enabled: role === "HL_Admin",
    refetchInterval: NEW_REGISTRATIONS_POLL_MS,
    refetchOnWindowFocus: true,
    retry: false,
  });
}
