import { api } from "@/lib/api";
import type { Account } from "@/lib/auth/authApi";
import type { LifecycleState } from "@/lib/candidates/candidatesApi";
import type { JobSource, JobStatus } from "@/lib/jobs/jobsApi";

import type {
  ApplicationAttentionItem,
  ApplicationStatusCounts,
  CandidateAnalytics,
  InactiveCandidate,
  JobAttentionItem,
  JobAttentionRule,
  JobsOverview,
  JobsSort,
  PipelineCounts,
  PipelinePage,
  QueueCandidate,
  ReferralJobRank,
  TodayMeeting,
} from "@/lib/dashboard/types";

/** Each service's dashboard routes behind the single public API origin. */
const CANDIDATES = "/candidates/admin/dashboard";
const JOBS = "/jobs/admin/dashboard";
const APPLICATIONS = "/applications/admin/dashboard";

async function get<T>(
  path: string,
  params?: Record<string, string | number | boolean>,
): Promise<T> {
  const { data } = await api.get<T>(path, params ? { params } : undefined);
  return data;
}

// candidate-service
export const fetchRegisteredQueue = () =>
  get<QueueCandidate[]>(`${CANDIDATES}/queue/registered`);
export const fetchInactiveCandidates = () =>
  get<InactiveCandidate[]>(`${CANDIDATES}/attention/candidates`);
export const fetchToday = () => get<TodayMeeting[]>(`${CANDIDATES}/today`);

export interface PipelineFilters {
  state?: LifecycleState;
  q?: string;
  include_declined?: boolean;
}

function pipelineParams(
  filters: PipelineFilters,
): Record<string, string | boolean> {
  const params: Record<string, string | boolean> = {};
  if (filters.state) params.state = filters.state;
  if (filters.q) params.q = filters.q;
  if (filters.include_declined) params.include_declined = true;
  return params;
}

/** Counts cover every state of the filter, so the state filter is not sent. */
export const fetchPipelineCounts = (filters: PipelineFilters) => {
  const params = pipelineParams(filters);
  delete params.state;
  return get<PipelineCounts>(`${CANDIDATES}/pipeline/counts`, params);
};

export const fetchPipelinePage = (
  filters: PipelineFilters,
  cursor: string | null,
) =>
  get<PipelinePage>(`${CANDIDATES}/pipeline`, {
    ...pipelineParams(filters),
    limit: 25,
    ...(cursor ? { cursor } : {}),
  });

export const fetchCandidateAnalytics = (from: string, to: string) =>
  get<CandidateAnalytics>(`${CANDIDATES}/analytics/candidates`, { from, to });

// job-service
export const fetchJobAttention = (rule: JobAttentionRule) =>
  get<JobAttentionItem[]>(`${JOBS}/attention/jobs`, { rule });

export interface JobsOverviewFilters {
  source?: JobSource;
  status?: JobStatus;
  sort: JobsSort;
}

export const fetchJobsOverview = (filters: JobsOverviewFilters) =>
  get<JobsOverview>(`${JOBS}/jobs`, {
    sort: filters.sort,
    ...(filters.source ? { source: filters.source } : {}),
    ...(filters.status ? { status: filters.status } : {}),
  });

export const fetchReferralRanking = () =>
  get<ReferralJobRank[]>(`${JOBS}/analytics/referral-jobs`);

// application-service
export const fetchApplicationAttention = () =>
  get<ApplicationAttentionItem[]>(`${APPLICATIONS}/attention/applications`);
export const fetchApplicationStatusCounts = () =>
  get<ApplicationStatusCounts>(`${APPLICATIONS}/analytics/applications`);

// identity-service: a meeting owner's account email (requirement 3.2).
export const fetchAccount = (accountId: string) =>
  get<Account>(`/identity/accounts/${accountId}`);
