import { api } from "@/lib/api";
import type { EmploymentType, Page, Seniority } from "@/lib/jobs/jobsApi";

/** job-service behind the single public API origin. */
const BASE = "/jobs/admin/external-jobs";

// Mirrors job-service app/schemas/external_jobs.py (external-job-feed 2.2).

export const PROVIDERS = [
  "greenhouse",
  "lever",
  "ashby",
  "workable",
  "structured_page",
  "fixture",
] as const;
export type Provider = (typeof PROVIDERS)[number];

export const SOURCE_RUN_OUTCOMES = [
  "succeeded",
  "failed",
  "skipped_not_approved",
  "blocked_url",
  "blocked_by_robots",
  "rate_limited",
  "access_denied",
  "malformed_response",
  "suspicious",
] as const;
export type SourceRunOutcome = (typeof SOURCE_RUN_OUTCOMES)[number];

export const RUN_OUTCOMES = ["succeeded", "partial", "failed"] as const;
export type IngestionRunOutcome = (typeof RUN_OUTCOMES)[number];
export type IngestionTrigger = "scheduled" | "manual";

export const REVIEW_KINDS = ["new", "change", "change_of_rejected"] as const;
export type ReviewKind = (typeof REVIEW_KINDS)[number];
export const DUPLICATE_STRENGTHS = ["strong", "possible"] as const;
export type DuplicateStrength = (typeof DUPLICATE_STRENGTHS)[number];
export const REJECTION_REASONS = [
  "not_relevant",
  "duplicate",
  "low_quality",
  "other",
] as const;
export type RejectionReason = (typeof REJECTION_REASONS)[number];
export type ReviewStatus = "Pending_Review" | "Approved" | "Rejected";
export type Presence = "Listed" | "Missing" | "Expired";
export type NormalizationStatus = "Pending" | "Normalized" | "Failed";
export type SourceAuditAction =
  "create" | "edit" | "approve" | "disable" | "enable" | "remove";

export interface SourceApproval {
  id: string;
  approved_by: string;
  note: string;
  approved_at: string;
}

export interface SourceAuditEntry {
  id: number;
  actor_id: string;
  action: SourceAuditAction;
  changed_fields: string[];
  created_at: string;
}

export interface LastSourceRun {
  id: string;
  ingestion_run_id: string;
  outcome: SourceRunOutcome;
  started_at: string;
  ended_at: string;
  error_category: string | null;
  error_message: string | null;
}

export interface ExternalSource {
  id: string;
  external_company_id: string;
  provider: Provider;
  source_identifier: string;
  enabled: boolean;
  min_interval_hours: number;
  last_run_at: string | null;
  created_at: string;
  updated_at: string;
  latest_approval: SourceApproval | null;
  last_source_run: LastSourceRun | null;
}

export interface ExternalSourceDetail extends ExternalSource {
  approvals: SourceApproval[];
  audit: SourceAuditEntry[];
}

export interface ExternalCompany {
  id: string;
  display_name: string;
  created_at: string;
  updated_at: string;
  sources: ExternalSource[];
}

export interface SourceInput {
  provider: Provider;
  source_identifier: string;
}

export interface ManualTriggerState {
  enabled: boolean;
  active_run_id: string | null;
}

export interface SourceRunCounts {
  fetched: number;
  malformed: number;
  new: number;
  changed: number;
  unchanged: number;
  pending_review: number;
  missing: number;
  expired: number;
}

export interface SourceRun {
  id: string;
  external_source_id: string;
  external_company_id: string;
  external_company: string;
  provider: Provider;
  outcome: SourceRunOutcome;
  started_at: string;
  ended_at: string;
  counts: SourceRunCounts;
  error_category: string | null;
  error_message: string | null;
}

export interface IngestionRun {
  id: string;
  trigger: IngestionTrigger;
  started_by: string | null;
  started_at: string;
  ended_at: string | null;
  outcome: IngestionRunOutcome | null;
}

export interface IngestionRunDetail extends IngestionRun {
  source_runs: SourceRun[];
}

export interface EvidenceSpan {
  start: number;
  end: number;
}

export interface NormalizedField {
  value: string | null;
  evidence: EvidenceSpan | null;
  confidence: number;
  warnings: string[];
}

export interface NormalizedJobFields {
  title: NormalizedField;
  company: NormalizedField;
  location: NormalizedField;
  workplace_type: NormalizedField;
  employment_type: NormalizedField;
  seniority: NormalizedField;
  description: NormalizedField;
  skills: NormalizedField[];
  requirements: NormalizedField[];
  preferred_qualifications: NormalizedField[];
  closing_date: NormalizedField;
  warnings: string[];
}

export interface ReviewItemSummary {
  id: string;
  external_job_id: string;
  title: string;
  company: string;
  provider: Provider;
  location: string;
  kind: ReviewKind;
  first_seen_at: string;
  queued_at: string;
  duplicate_strength: DuplicateStrength | null;
  has_warnings: boolean;
}

export interface NeedsProcessingItem {
  id: string;
  external_job_id: string;
  title: string;
  company: string;
  provider: Provider;
  normalization_status: NormalizationStatus;
  normalization_attempts: number;
  needs_manual_retry: boolean;
  created_at: string;
}

export interface Provenance {
  provider: Provider;
  external_company_id: string;
  external_company: string;
  external_source_id: string;
  provider_job_key: string;
  canonical_source_url: string;
  apply_url: string | null;
  posted_at: string | null;
  updated_at_source: string | null;
  first_seen_at: string;
  last_seen_at: string;
  ingestion_run_id: string;
  source_content_truncated: boolean;
  source_content_deleted: boolean;
}

export interface DuplicateFlag {
  id: string;
  strength: DuplicateStrength;
  other_kind: "external_job" | "job";
  other_id: string;
  other_title: string | null;
  other_company: string | null;
  other_status: string | null;
  signals: string[];
  confirmed: boolean;
}

export type FieldValue = string | string[] | null;

export interface FieldDiff {
  field: string;
  before: FieldValue;
  after: FieldValue;
}

export interface ReviewHistoryEntry {
  id: number;
  external_job_version_id: string;
  actor_id: string;
  actor_is_system: boolean;
  from_status: ReviewStatus | null;
  to_status: ReviewStatus;
  reason_code: RejectionReason | null;
  note: string | null;
  changed_fields: string[] | null;
  created_at: string;
}

export interface PreviousRejection {
  reason_code: RejectionReason | null;
  note: string | null;
  rejected_at: string;
}

export interface ReviewItemDetail {
  id: string;
  external_job_id: string;
  review_status: ReviewStatus;
  review_kind: ReviewKind | null;
  presence: Presence;
  normalization_status: NormalizationStatus;
  normalized_job: NormalizedJobFields | null;
  source_content: string | null;
  provenance: Provenance;
  duplicate_flags: DuplicateFlag[];
  differences_from_last_decision: FieldDiff[];
  differences_from_linked_job: FieldDiff[];
  needs_value: string[];
  previous_rejection: PreviousRejection | null;
  linked_job_id: string | null;
  history: ReviewHistoryEntry[];
}

/** Approval body (ReviewApproveIn): any edited Job field, plus the duplicate confirmation. */
export interface ReviewApproveInput {
  title?: string;
  company_name?: string;
  location?: string;
  is_remote?: boolean;
  employment_type?: EmploymentType;
  seniority?: Seniority;
  description?: string;
  required_skills?: string[];
  nice_to_have_skills?: string[];
  application_link?: string;
  expiry_date?: string;
  confirm_duplicates?: boolean;
}

export interface ReviewRejectInput {
  reason_code: RejectionReason;
  note?: string;
}

export interface ReviewQueueFilters {
  company_id?: string;
  provider?: Provider;
  source_id?: string;
  kind?: ReviewKind;
  duplicate_strength?: DuplicateStrength;
  has_warnings?: boolean;
}

/** Where a Linked_Job came from, on the HL_Admin job detail only (16.11). */
export interface ExternalLinkage {
  canonical_source_url: string;
  review_item_id: string;
  provider: Provider;
  external_company_id: string;
  external_company: string;
}

// -- companies and sources ------------------------------------------------------

export async function fetchCompanies(): Promise<ExternalCompany[]> {
  const { data } = await api.get<ExternalCompany[]>(`${BASE}/companies`);
  return data;
}

export async function fetchCompany(
  companyId: string,
): Promise<ExternalCompany> {
  const { data } = await api.get<ExternalCompany>(
    `${BASE}/companies/${companyId}`,
  );
  return data;
}

export async function createCompany(
  displayName: string,
): Promise<ExternalCompany> {
  const { data } = await api.post<ExternalCompany>(`${BASE}/companies`, {
    display_name: displayName,
  });
  return data;
}

export async function updateCompany(
  companyId: string,
  displayName: string,
): Promise<ExternalCompany> {
  const { data } = await api.patch<ExternalCompany>(
    `${BASE}/companies/${companyId}`,
    { display_name: displayName },
  );
  return data;
}

function sourceUrl(companyId: string, sourceId: string): string {
  return `${BASE}/companies/${companyId}/sources/${sourceId}`;
}

export async function createSource(
  companyId: string,
  body: SourceInput,
): Promise<ExternalSourceDetail> {
  const { data } = await api.post<ExternalSourceDetail>(
    `${BASE}/companies/${companyId}/sources`,
    body,
  );
  return data;
}

export async function updateSource(
  companyId: string,
  sourceId: string,
  body: Partial<SourceInput>,
): Promise<ExternalSourceDetail> {
  const { data } = await api.patch<ExternalSourceDetail>(
    sourceUrl(companyId, sourceId),
    body,
  );
  return data;
}

export async function approveSource(
  companyId: string,
  sourceId: string,
  note: string,
): Promise<ExternalSourceDetail> {
  const { data } = await api.post<ExternalSourceDetail>(
    `${sourceUrl(companyId, sourceId)}/approve`,
    { note },
  );
  return data;
}

export async function disableSource(
  companyId: string,
  sourceId: string,
): Promise<ExternalSourceDetail> {
  const { data } = await api.post<ExternalSourceDetail>(
    `${sourceUrl(companyId, sourceId)}/disable`,
  );
  return data;
}

export async function enableSource(
  companyId: string,
  sourceId: string,
): Promise<ExternalSourceDetail> {
  const { data } = await api.post<ExternalSourceDetail>(
    `${sourceUrl(companyId, sourceId)}/enable`,
  );
  return data;
}

// -- ingestion runs -----------------------------------------------------------------

export async function fetchRuns(): Promise<IngestionRun[]> {
  const { data } = await api.get<IngestionRun[]>(`${BASE}/ingestion-runs`);
  return data;
}

export async function fetchRun(runId: string): Promise<IngestionRunDetail> {
  const { data } = await api.get<IngestionRunDetail>(
    `${BASE}/ingestion-runs/${runId}`,
  );
  return data;
}

export async function fetchTriggerState(): Promise<ManualTriggerState> {
  const { data } = await api.get<ManualTriggerState>(
    `${BASE}/ingestion-runs/trigger`,
  );
  return data;
}

export async function startRun(
  sourceId: string | null,
): Promise<{ run_id: string }> {
  const { data } = await api.post<{ run_id: string }>(
    `${BASE}/ingestion-runs`,
    sourceId ? { source_id: sourceId } : {},
  );
  return data;
}

// -- review queue ---------------------------------------------------------------------

export async function fetchReviewQueue(
  filters: ReviewQueueFilters,
  cursor: string | null,
): Promise<Page<ReviewItemSummary>> {
  const { data } = await api.get<Page<ReviewItemSummary>>(
    `${BASE}/review-queue`,
    { params: { ...filters, ...(cursor ? { cursor } : {}) } },
  );
  return data;
}

export async function fetchReviewCount(): Promise<number> {
  const { data } = await api.get<{ count: number }>(
    `${BASE}/review-queue/count`,
  );
  return data.count;
}

export async function fetchNeedsProcessing(): Promise<NeedsProcessingItem[]> {
  const { data } = await api.get<NeedsProcessingItem[]>(
    `${BASE}/review-queue/needs-processing`,
  );
  return data;
}

export async function fetchReviewItem(
  reviewItemId: string,
): Promise<ReviewItemDetail> {
  const { data } = await api.get<ReviewItemDetail>(
    `${BASE}/review-queue/${reviewItemId}`,
  );
  return data;
}

export async function approveReviewItem(
  reviewItemId: string,
  body: ReviewApproveInput,
): Promise<ReviewItemDetail> {
  const { data } = await api.post<ReviewItemDetail>(
    `${BASE}/review-queue/${reviewItemId}/approve`,
    body,
  );
  return data;
}

export async function rejectReviewItem(
  reviewItemId: string,
  body: ReviewRejectInput,
): Promise<ReviewItemDetail> {
  const { data } = await api.post<ReviewItemDetail>(
    `${BASE}/review-queue/${reviewItemId}/reject`,
    body,
  );
  return data;
}

export async function retryNormalization(
  reviewItemId: string,
): Promise<ReviewItemDetail> {
  const { data } = await api.post<ReviewItemDetail>(
    `${BASE}/review-queue/${reviewItemId}/retry`,
  );
  return data;
}
