import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import {
  type Band,
  type SearchRequest,
  fetchCandidateMatchesAdmin,
  fetchJobRanking,
  fetchOwnGuidance,
  fetchOwnMatch,
  fetchOwnMatches,
  fetchShortlist,
  recommendCandidate,
  requestRankingRecompute,
  searchCandidates,
} from "@/lib/matching/matchingApi";

export const OWN_MATCHES_QUERY_KEY = ["matching", "me", "matches"] as const;

const ownMatchKey = (jobId: string, lang: string) =>
  ["matching", "me", "matches", jobId, lang] as const;
const ownGuidanceKey = (jobId: string | null, lang: string) =>
  ["matching", "me", "guidance", jobId ?? "general", lang] as const;
const rankingKey = (jobId: string, band: Band | null, lang: string) =>
  ["matching", "admin", "ranking", jobId, band ?? "all", lang] as const;
const rankingPrefix = (jobId: string) =>
  ["matching", "admin", "ranking", jobId] as const;
const shortlistKey = (jobId: string) =>
  ["matching", "admin", "shortlist", jobId] as const;
const candidateMatchesKey = (recordId: string, lang: string) =>
  ["matching", "admin", "candidate", recordId, lang] as const;

// Candidate. Each request carries the interface language, so the explanations
// and tips come back in it; switching language fetches them again.

/** How often an empty list is asked for again while Matches are being prepared. */
export const MATCHES_POLL_MS = 3_000;

export function useOwnMatches(pollWhileEmpty = false) {
  const { i18n } = useTranslation();
  const lang = i18n.language;
  return useQuery({
    queryKey: [...OWN_MATCHES_QUERY_KEY, lang],
    queryFn: () => fetchOwnMatches(lang),
    retry: false,
    refetchInterval: (query) => {
      const data = query.state.data;
      return pollWhileEmpty && Array.isArray(data) && data.length === 0
        ? MATCHES_POLL_MS
        : false;
    },
  });
}

export function useOwnMatch(jobId: string) {
  const { i18n } = useTranslation();
  const lang = i18n.language;
  return useQuery({
    queryKey: ownMatchKey(jobId, lang),
    queryFn: () => fetchOwnMatch(jobId, lang),
    enabled: Boolean(jobId),
    retry: false,
  });
}

/** General guidance (jobId null) or guidance for one job, fetched on demand. */
export function useOwnGuidance(jobId: string | null, enabled = true) {
  const { i18n } = useTranslation();
  const lang = i18n.language;
  return useQuery({
    queryKey: ownGuidanceKey(jobId, lang),
    queryFn: () => fetchOwnGuidance(jobId, lang),
    enabled,
    retry: false,
  });
}

// HL_Admin. The ranking and per-candidate matches carry the interface
// language too, so the admin reads the explanations in it.

export function useJobRanking(jobId: string, band: Band | null) {
  const { i18n } = useTranslation();
  const lang = i18n.language;
  return useQuery({
    queryKey: rankingKey(jobId, band, lang),
    queryFn: () => fetchJobRanking(jobId, band, lang),
    enabled: Boolean(jobId),
    retry: false,
  });
}

export function useRecomputeRanking(jobId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => requestRankingRecompute(jobId),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: rankingPrefix(jobId) }),
  });
}

export function useShortlist(jobId: string) {
  return useQuery({
    queryKey: shortlistKey(jobId),
    queryFn: () => fetchShortlist(jobId),
    enabled: Boolean(jobId),
    retry: false,
  });
}

export interface RecommendVariables {
  recordId: string;
  confirmBelowThreshold: boolean;
}

/**
 * The Recommendation_Action. A 409 `below_threshold_confirmation_required` is
 * left on `error` for the caller (read it with `belowThresholdOf`), which asks
 * for the soft confirmation and calls again with `confirmBelowThreshold`.
 */
export function useRecommend(jobId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ recordId, confirmBelowThreshold }: RecommendVariables) =>
      recommendCandidate(jobId, recordId, confirmBelowThreshold),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: shortlistKey(jobId) }),
  });
}

export function useCandidateMatchesAdmin(recordId: string) {
  const { i18n } = useTranslation();
  const lang = i18n.language;
  return useQuery({
    queryKey: candidateMatchesKey(recordId, lang),
    queryFn: () => fetchCandidateMatchesAdmin(recordId, lang),
    enabled: Boolean(recordId),
    retry: false,
  });
}

export function useAdminSearch() {
  return useMutation({
    mutationFn: (request: SearchRequest) => searchCandidates(request),
  });
}
