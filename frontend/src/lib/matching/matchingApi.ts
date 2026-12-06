import { isAxiosError } from "axios";

import { api } from "@/lib/api";

/** ai-matching-service behind the single public API origin. */
const AI = "/ai";

export const BANDS = ["Recommended", "Possible_Fit", "Stretch"] as const;
export type Band = (typeof BANDS)[number];

/** EvidenceOut: the confirmed fact or profile field a statement rests on. */
export interface Evidence {
  kind: "fact" | "profile" | "note";
  key: string;
  snippet: string;
}

export interface Strength {
  requirement: string;
  evidence: Evidence;
}

export interface Gap {
  requirement: string;
  severity: "required" | "nice_to_have";
}

export interface Uncertainty {
  requirement: string;
  evidence: Evidence;
}

/** ExplanationSelf. */
export interface Explanation {
  reason: string;
  strengths: Strength[];
  gaps: Gap[];
  uncertainties: Uncertainty[];
}

/** ExplanationAdmin: adds the score breakdown, admin only. */
export interface ExplanationAdmin extends Explanation {
  components: Record<string, number>;
}

/** JobSummaryOut. */
export interface JobSummary {
  job_id: string;
  title: string;
  company_name: string;
  location: string | null;
  remote: string | null;
  status: string;
}

/** MatchSelf: the candidate's own score for one job. */
export interface MatchSelf {
  job: JobSummary;
  score: number;
  band: Band;
  explanation: Explanation;
  stale: boolean;
  computed_at: string;
}

/** MatchAdmin: one candidate in a job's ranking. */
export interface MatchAdmin {
  record_id: string;
  full_name: string;
  lifecycle_state: string;
  score: number;
  band: Band;
  explanation: ExplanationAdmin;
  stale: boolean;
  computed_at: string;
  /** The job; set on the per-candidate list (GET /admin/candidates/{id}/matches). */
  job?: JobSummary | null;
}

/** NotConfirmedOut: the candidate has no confirmed CV yet. */
export interface NotConfirmed {
  status: "cv_not_confirmed";
}

export interface GuidanceItem {
  priority: number;
  title: string;
  why: string;
  evidence: Evidence | null;
}

/** CvGuidanceSelf. */
export interface CvGuidance {
  job: JobSummary | null;
  items: GuidanceItem[];
  stale: boolean;
}

/** ShortlistEntryOut. */
export interface ShortlistEntry {
  record_id: string;
  job_id?: string;
  created_at?: string;
}

/** SearchFiltersIn. Every key is sent, empty ones as null. */
export interface SearchFilters {
  skills: string[];
  education: string | null;
  location: string | null;
  lifecycle_state: string | null;
  min_years: number | null;
  available: boolean | null;
}

export const MAX_QUERY_LENGTH = 500;

/** SearchIn. */
export interface SearchRequest {
  filters: SearchFilters;
  query: string | null;
  page: number;
  page_size: number;
}

/** SearchExplanationOut. */
export interface SearchExplanation {
  matched_filters: string[];
  matched_facts: Evidence[];
  job_band: Band | null;
}

/** SearchHitOut. */
export interface SearchHit {
  record_id: string;
  full_name: string;
  lifecycle_state: string;
  rank_score: number;
  explanation: SearchExplanation;
}

/** SearchResultPageOut. */
export interface SearchResultPage {
  items: SearchHit[];
  total: number;
  intent: "filter" | "list" | "rank";
  no_match: boolean;
}

export function isNotConfirmed(value: unknown): value is NotConfirmed {
  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value) &&
    (value as { status?: unknown }).status === "cv_not_confirmed"
  );
}

/** A Matches call that takes longer than this counts as failed (11.8). */
export const MATCHES_TIMEOUT_MS = 10_000;

// Candidate (own record only).

export async function fetchOwnMatches(
  lang: string,
): Promise<MatchSelf[] | NotConfirmed> {
  const { data } = await api.get<MatchSelf[] | NotConfirmed>(
    `${AI}/matches/me`,
    { params: { lang }, timeout: MATCHES_TIMEOUT_MS },
  );
  return data;
}

export async function fetchOwnMatch(
  jobId: string,
  lang: string,
): Promise<MatchSelf | NotConfirmed> {
  const { data } = await api.get<MatchSelf | NotConfirmed>(
    `${AI}/matches/me/jobs/${jobId}`,
    { params: { lang } },
  );
  return data;
}

/**
 * General guidance, or guidance tailored to one job. `lang` asks for the
 * explanations and tips in the interface language.
 */
export async function fetchOwnGuidance(
  jobId: string | null,
  lang: string,
): Promise<CvGuidance | NotConfirmed> {
  const path = jobId ? `${AI}/guidance/me/jobs/${jobId}` : `${AI}/guidance/me`;
  const { data } = await api.get<CvGuidance | NotConfirmed>(path, {
    params: { lang },
  });
  return data;
}

// HL_Admin.

export async function fetchJobRanking(
  jobId: string,
  band: Band | null,
  lang: string,
): Promise<MatchAdmin[]> {
  const { data } = await api.get<MatchAdmin[]>(
    `${AI}/admin/jobs/${jobId}/ranking`,
    { params: band ? { band, lang } : { lang } },
  );
  return data;
}

export async function requestRankingRecompute(jobId: string): Promise<void> {
  await api.post(`${AI}/admin/jobs/${jobId}/ranking/recompute`);
}

export async function fetchShortlist(jobId: string): Promise<ShortlistEntry[]> {
  const { data } = await api.get<ShortlistEntry[]>(
    `${AI}/admin/jobs/${jobId}/shortlist`,
  );
  return data;
}

/**
 * The Recommendation_Action. Below the Recommended band without confirmation
 * the backend answers 409 `below_threshold_confirmation_required`; read it with
 * `belowThresholdOf`.
 */
export async function recommendCandidate(
  jobId: string,
  recordId: string,
  confirmBelowThreshold: boolean,
): Promise<ShortlistEntry> {
  const { data } = await api.post<ShortlistEntry>(
    `${AI}/admin/jobs/${jobId}/shortlist`,
    { record_id: recordId, confirm_below_threshold: confirmBelowThreshold },
  );
  return data;
}

export async function fetchCandidateMatchesAdmin(
  recordId: string,
  lang: string,
): Promise<MatchAdmin[]> {
  const { data } = await api.get<MatchAdmin[]>(
    `${AI}/admin/candidates/${recordId}/matches`,
    { params: { lang } },
  );
  return data;
}

export async function searchCandidates(
  request: SearchRequest,
): Promise<SearchResultPage> {
  const { data } = await api.post<SearchResultPage>(
    `${AI}/admin/search`,
    request,
  );
  return data;
}

// Errors.

interface MatchingErrorEnvelope {
  error?: {
    code?: string;
    field?: string;
    detail?: { score?: number; band?: Band };
  };
}

/** The backend error envelope's body, if the error carries one. */
export function matchingErrorOf(
  error: unknown,
): MatchingErrorEnvelope["error"] | undefined {
  if (!isAxiosError(error)) return undefined;
  const body = error.response?.data as MatchingErrorEnvelope | undefined;
  return typeof body === "object" && body !== null ? body.error : undefined;
}

export const BELOW_THRESHOLD_CODE = "below_threshold_confirmation_required";

/** The score and band named by a 409 below-threshold answer, if it is one. */
export function belowThresholdOf(
  error: unknown,
): { score: number; band: Band } | undefined {
  if (!isAxiosError(error) || error.response?.status !== 409) return undefined;
  const body = matchingErrorOf(error);
  if (body?.code !== BELOW_THRESHOLD_CODE) return undefined;
  const score = body.detail?.score;
  const band = body.detail?.band;
  return typeof score === "number" && band ? { score, band } : undefined;
}

/** True when a candidate-facing request was answered 404 (not available). */
export function isNotFound(error: unknown): boolean {
  return isAxiosError(error) && error.response?.status === 404;
}
