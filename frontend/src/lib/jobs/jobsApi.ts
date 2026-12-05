import { api } from "@/lib/api";
import type { ExternalLinkage } from "@/lib/externalJobs/externalJobsApi";

/** job-service behind the single public API origin. */
const JOBS = "/jobs";

export const JOB_STATUSES = ["Open", "Paused", "Closed"] as const;
export type JobStatus = (typeof JOB_STATUSES)[number];
export const JOB_SOURCES = ["HL_Posted", "Referral"] as const;
export type JobSource = (typeof JOB_SOURCES)[number];
export const EMPLOYMENT_TYPES = [
  "Full_Time",
  "Part_Time",
  "Contract",
  "Internship",
] as const;
export type EmploymentType = (typeof EMPLOYMENT_TYPES)[number];
export const SENIORITIES = ["Junior", "Mid", "Senior", "Lead"] as const;
export type Seniority = (typeof SENIORITIES)[number];
export const JOB_REASONS = [
  "Created",
  "Paused",
  "Resumed",
  "Closed",
  "Expired",
] as const;
export type JobReason = (typeof JOB_REASONS)[number];

export interface SalaryRange {
  minimum: number;
  maximum: number;
  currency: string;
}

/** Create body (JobCreateIn). There is no source, owner or status field. */
export interface JobInput {
  title: string;
  company_name: string;
  location: string;
  is_remote: boolean;
  employment_type: EmploymentType;
  seniority: Seniority;
  description: string;
  required_skills: string[];
  nice_to_have_skills: string[];
  salary: SalaryRange | null;
  application_link: string;
  expiry_date: string;
}

/** Edit body (JobPatchIn): any subset; ``salary: null`` removes the range. */
export type JobPatch = Partial<JobInput>;

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface StatusHistoryEntry {
  id: number;
  from_status: JobStatus | null;
  to_status: JobStatus;
  actor_id: string;
  actor_is_system: boolean;
  reason: JobReason;
  created_at: string;
}

export interface ReferralCount {
  available: boolean;
  count: number | null;
}

interface JobFieldsRead extends JobInput {
  id: string;
  source: JobSource;
  posted_by: string;
  status: JobStatus;
  is_open: boolean;
  revision: number;
  created_at: string;
  updated_at: string;
  allowed_transitions: JobStatus[];
}

/** HL_Admin detail (JobAdminDetail). No count, candidate or score field. */
export interface JobAdminDetail extends JobFieldsRead {
  closed_reason: JobReason | null;
  closed_at: string | null;
  history: StatusHistoryEntry[];
  /** external-job-feed 16.11: where a Linked_Job came from; HL_Admin detail only. */
  external_linkage?: ExternalLinkage | null;
}

export interface JobAdminListItem {
  id: string;
  title: string;
  company_name: string;
  source: JobSource;
  status: JobStatus;
  is_open: boolean;
  posted_by: string;
  expiry_date: string;
  created_at: string;
  revision: number;
  /** Null for HL-posted jobs, and when the referrer's name is unavailable. */
  referrer: { full_name: string | null; company_name: string | null } | null;
}

/** The owning Referrer's view (JobReferrerRead). No candidate data. */
export interface JobReferrerRead extends JobFieldsRead {
  referral_count: ReferralCount;
}

/** The approved Candidate's view (JobCandidateRead). No owner, history or count. */
export interface JobCandidateRead {
  id: string;
  title: string;
  company_name: string;
  location: string;
  is_remote: boolean;
  employment_type: EmploymentType;
  seniority: Seniority;
  description: string;
  required_skills: string[];
  nice_to_have_skills: string[];
  salary: SalaryRange | null;
  application_link: string;
  source: JobSource;
  expiry_date: string;
  referral_available: boolean;
}

export interface AdminJobFilters {
  source?: JobSource;
  status?: JobStatus;
  q?: string;
}

export interface CandidateJobFilters {
  source?: JobSource;
  employment_type?: EmploymentType;
  seniority?: Seniority;
  is_remote?: boolean;
  q?: string;
}

function params(
  filters: object,
  cursor: string | null | undefined,
): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(filters)) {
    if (value === undefined || value === null || value === "") continue;
    out[key] = String(value);
  }
  if (cursor) out.cursor = cursor;
  return out;
}

// -- Referrer ---------------------------------------------------------------

export async function fetchReferrerJobs(
  cursor?: string | null,
): Promise<Page<JobReferrerRead>> {
  const { data } = await api.get<Page<JobReferrerRead>>(
    `${JOBS}/referrer/jobs`,
    { params: params({}, cursor) },
  );
  return data;
}

export async function fetchReferrerJob(
  jobId: string,
): Promise<JobReferrerRead> {
  const { data } = await api.get<JobReferrerRead>(
    `${JOBS}/referrer/jobs/${jobId}`,
  );
  return data;
}

export async function createReferrerJob(
  body: JobInput,
): Promise<JobReferrerRead> {
  const { data } = await api.post<JobReferrerRead>(
    `${JOBS}/referrer/jobs`,
    body,
  );
  return data;
}

export async function updateReferrerJob(
  jobId: string,
  body: JobPatch,
): Promise<JobReferrerRead> {
  const { data } = await api.patch<JobReferrerRead>(
    `${JOBS}/referrer/jobs/${jobId}`,
    body,
  );
  return data;
}

export async function changeReferrerJobStatus(
  jobId: string,
  status: JobStatus,
): Promise<JobReferrerRead> {
  const { data } = await api.post<JobReferrerRead>(
    `${JOBS}/referrer/jobs/${jobId}/status`,
    { status },
  );
  return data;
}

// -- HL_Admin ---------------------------------------------------------------

export async function fetchAdminJobs(
  filters: AdminJobFilters,
  cursor?: string | null,
): Promise<Page<JobAdminListItem>> {
  const { data } = await api.get<Page<JobAdminListItem>>(`${JOBS}/admin/jobs`, {
    params: params(filters, cursor),
  });
  return data;
}

export async function fetchAdminJob(jobId: string): Promise<JobAdminDetail> {
  const { data } = await api.get<JobAdminDetail>(`${JOBS}/admin/jobs/${jobId}`);
  return data;
}

export async function createAdminJob(body: JobInput): Promise<JobAdminDetail> {
  const { data } = await api.post<JobAdminDetail>(`${JOBS}/admin/jobs`, body);
  return data;
}

export async function updateAdminJob(
  jobId: string,
  body: JobPatch,
): Promise<JobAdminDetail> {
  const { data } = await api.patch<JobAdminDetail>(
    `${JOBS}/admin/jobs/${jobId}`,
    body,
  );
  return data;
}

export async function changeAdminJobStatus(
  jobId: string,
  status: JobStatus,
): Promise<JobAdminDetail> {
  const { data } = await api.post<JobAdminDetail>(
    `${JOBS}/admin/jobs/${jobId}/status`,
    { status },
  );
  return data;
}

// -- Candidate --------------------------------------------------------------

export async function fetchCandidateJobs(
  filters: CandidateJobFilters,
  cursor?: string | null,
): Promise<Page<JobCandidateRead>> {
  const { data } = await api.get<Page<JobCandidateRead>>(
    `${JOBS}/candidate/jobs`,
    { params: params(filters, cursor) },
  );
  return data;
}

export async function fetchCandidateJob(
  jobId: string,
): Promise<JobCandidateRead> {
  const { data } = await api.get<JobCandidateRead>(
    `${JOBS}/candidate/jobs/${jobId}`,
  );
  return data;
}
