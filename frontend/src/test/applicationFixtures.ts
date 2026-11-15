import { AxiosError, type AxiosResponse } from "axios";

import type {
  ApplicationAdminDetail,
  ApplicationAdminItem,
  ApplicationCandidate,
  ApplicationStatus,
  JobSummary,
} from "@/lib/applications/schemas";

/** What the server allows a Candidate to report next, per status. */
const ALLOWED: Record<ApplicationStatus, ApplicationStatus[]> = {
  Interested: ["Submitted", "Withdrawn"],
  Submitted: ["Interviewing", "Rejected", "Withdrawn"],
  Interviewing: ["Offer", "Rejected", "Withdrawn"],
  Offer: ["Hired", "Withdrawn", "Declined_By_Candidate"],
  Hired: [],
  Rejected: [],
  Withdrawn: [],
  Declined_By_Candidate: [],
  Stale: ["Submitted", "Interviewing", "Offer", "Rejected", "Withdrawn"],
};

export const JOB: JobSummary = {
  title: "Backend Engineer",
  company_name: "Acme",
  is_open: true,
  application_link: "https://acme.example/careers/backend?ref=hl",
};

export function candidateApplication(
  status: ApplicationStatus = "Interested",
  overrides: Partial<ApplicationCandidate> = {},
): ApplicationCandidate {
  return {
    id: "app-1",
    job_id: "job-1",
    status,
    created_at: "2026-11-01T09:00:00Z",
    status_changed_at: "2026-11-02T10:30:00Z",
    allowed_statuses: ALLOWED[status],
    job: JOB,
    job_details_available: true,
    ...overrides,
  };
}

export function adminItem(
  overrides: Partial<ApplicationAdminItem> = {},
): ApplicationAdminItem {
  return {
    id: "app-1",
    job_id: "11111111-1111-4111-8111-111111111111",
    candidate_account_id: "22222222-2222-4222-8222-222222222222",
    status: "Submitted",
    needs_attention: false,
    created_at: "2026-11-01T09:00:00Z",
    status_changed_at: "2026-11-02T10:30:00Z",
    submission_marker_at: "2026-11-02T10:30:00Z",
    job: JOB,
    job_details_available: true,
    candidate: {
      record_id: "rec-1",
      full_name: "Dana Haddad",
      lifecycle_state: "Approved_Active",
    },
    candidate_details_available: true,
    ...overrides,
  };
}

export function adminDetail(
  overrides: Partial<ApplicationAdminDetail> = {},
): ApplicationAdminDetail {
  return {
    ...adminItem(),
    placement_status: null,
    timeline: [
      {
        from_status: null,
        to_status: "Interested",
        actor_id: "22222222-2222-4222-8222-222222222222",
        actor_kind: "Candidate",
        is_override: false,
        created_at: "2026-11-01T09:00:00Z",
      },
      {
        from_status: "Interested",
        to_status: "Submitted",
        actor_id: "33333333-3333-4333-8333-333333333333",
        actor_kind: "HL_Admin",
        is_override: true,
        created_at: "2026-11-02T10:30:00Z",
      },
    ],
    ...overrides,
  };
}

/** An axios error carrying the backend error envelope. */
export function apiError(
  status: number,
  code: string,
  extra: Record<string, unknown> = {},
): AxiosError {
  return new AxiosError("request failed", "ERR_BAD_REQUEST", undefined, {}, {
    status,
    data: { error: { code, message: code, fields: [], ...extra } },
  } as AxiosResponse);
}
