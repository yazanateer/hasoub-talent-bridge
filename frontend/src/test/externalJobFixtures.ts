import type {
  ExternalCompany,
  ExternalSource,
  IngestionRun,
  IngestionRunDetail,
  NormalizedField,
  ReviewItemDetail,
  ReviewItemSummary,
  SourceRun,
} from "@/lib/externalJobs/externalJobsApi";

/** external-job-feed test data; shapes follow job-service's schemas. */
export function source(extra: Partial<ExternalSource> = {}): ExternalSource {
  return {
    id: "src-1",
    external_company_id: "co-1",
    provider: "greenhouse",
    source_identifier: "acme",
    enabled: true,
    min_interval_hours: 20,
    last_run_at: "2026-12-01T09:00:00Z",
    created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-01T09:00:00Z",
    latest_approval: {
      id: "ap-1",
      approved_by: "admin-1",
      note: "Public board terms",
      approved_at: "2026-11-02T09:00:00Z",
    },
    last_source_run: {
      id: "sr-1",
      ingestion_run_id: "run-1",
      outcome: "succeeded",
      started_at: "2026-12-01T09:00:00Z",
      ended_at: "2026-12-01T09:01:00Z",
      error_category: null,
      error_message: null,
    },
    ...extra,
  };
}

export function company(extra: Partial<ExternalCompany> = {}): ExternalCompany {
  return {
    id: "co-1",
    display_name: "Acme",
    created_at: "2026-11-01T09:00:00Z",
    updated_at: "2026-11-01T09:00:00Z",
    sources: [source()],
    ...extra,
  };
}

export function sourceRun(extra: Partial<SourceRun> = {}): SourceRun {
  return {
    id: "sr-1",
    external_source_id: "src-1",
    external_company_id: "co-1",
    external_company: "Acme",
    provider: "greenhouse",
    outcome: "succeeded",
    started_at: "2026-12-01T09:00:00Z",
    ended_at: "2026-12-01T09:01:00Z",
    counts: {
      fetched: 4,
      malformed: 0,
      new: 2,
      changed: 1,
      unchanged: 1,
      pending_review: 3,
      missing: 0,
      expired: 0,
    },
    error_category: null,
    error_message: null,
    ...extra,
  };
}

export function run(extra: Partial<IngestionRun> = {}): IngestionRun {
  return {
    id: "run-1",
    trigger: "scheduled",
    started_by: null,
    started_at: "2026-12-01T09:00:00Z",
    ended_at: "2026-12-01T09:02:00Z",
    outcome: "partial",
    ...extra,
  };
}

export function runDetail(
  extra: Partial<IngestionRunDetail> = {},
): IngestionRunDetail {
  return { ...run(), source_runs: [sourceRun()], ...extra };
}

export function summary(
  extra: Partial<ReviewItemSummary> = {},
): ReviewItemSummary {
  return {
    id: "ver-1",
    external_job_id: "ej-1",
    title: "Backend Engineer",
    company: "Acme",
    provider: "greenhouse",
    location: "Haifa",
    kind: "new",
    first_seen_at: "2026-12-01T09:00:00Z",
    queued_at: "2026-12-01T09:00:00Z",
    duplicate_strength: null,
    has_warnings: false,
    ...extra,
  };
}

export const SOURCE_TEXT =
  "Backend Engineer\nLocation: Haifa\nFull-time, Mid-level.\nRequirements\n- Python\n- PostgreSQL";

function field(
  value: string | null,
  start?: number,
  confidence = 0.8,
): NormalizedField {
  return {
    value,
    evidence:
      value !== null && start !== undefined
        ? { start, end: start + value.length }
        : null,
    confidence,
    warnings: [],
  };
}

export function reviewItem(
  extra: Partial<ReviewItemDetail> = {},
): ReviewItemDetail {
  return {
    id: "ver-1",
    external_job_id: "ej-1",
    review_status: "Pending_Review",
    review_kind: "new",
    presence: "Listed",
    normalization_status: "Normalized",
    normalized_job: {
      title: field("Backend Engineer", 0, 0.95),
      company: field(null),
      location: field("Haifa", 27),
      workplace_type: field(null),
      employment_type: field("Full_Time"),
      seniority: field("Mid"),
      description: field("Build APIs."),
      skills: [field("Python", 70), field("PostgreSQL", 79)],
      requirements: [],
      preferred_qualifications: [],
      closing_date: field(null),
      warnings: [],
    },
    source_content: SOURCE_TEXT,
    provenance: {
      provider: "greenhouse",
      external_company_id: "co-1",
      external_company: "Acme",
      external_source_id: "src-1",
      provider_job_key: "id:1001",
      canonical_source_url: "https://jobs.example.com/acme/1001",
      apply_url: "https://jobs.example.com/acme/1001/apply",
      posted_at: "2026-11-20",
      updated_at_source: null,
      first_seen_at: "2026-12-01T09:00:00Z",
      last_seen_at: "2026-12-02T09:00:00Z",
      ingestion_run_id: "run-1",
      source_content_truncated: false,
      source_content_deleted: false,
    },
    duplicate_flags: [],
    differences_from_last_decision: [],
    differences_from_linked_job: [],
    needs_value: [],
    previous_rejection: null,
    linked_job_id: null,
    history: [],
    ...extra,
  };
}
