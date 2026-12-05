import type {
  ReferralAdminDetail,
  ReferralAdminItem,
  ReferralCandidate,
  ReferralReferrer,
  ReferralStatus,
} from "@/lib/referrals/schemas";

export const CHANGED_AT = "2026-11-20T10:00:00+00:00";

export function candidateReferral(
  status: ReferralStatus = "Requested",
  overrides: Partial<ReferralCandidate> = {},
): ReferralCandidate {
  return {
    id: "ref-1",
    job_id: "job-1",
    status,
    created_at: "2026-11-18T09:00:00+00:00",
    status_changed_at: CHANGED_AT,
    job_title: "Backend Engineer",
    job_company_name: "Acme",
    job_details_available: true,
    ...overrides,
  };
}

export function adminReferralItem(
  status: ReferralStatus = "Requested",
  overrides: Partial<ReferralAdminItem> = {},
): ReferralAdminItem {
  return {
    id: "ref-1",
    job_id: "11111111-1111-4111-8111-111111111111",
    candidate_account_id: "22222222-2222-4222-8222-222222222222",
    status,
    created_at: "2026-11-18T09:00:00+00:00",
    status_changed_at: CHANGED_AT,
    job_title: "Backend Engineer",
    job_company_name: "Acme",
    job_details_available: true,
    candidate_full_name: "Dana Haddad",
    candidate_details_available: true,
    ...overrides,
  };
}

export function adminReferralDetail(
  status: ReferralStatus = "Requested",
  overrides: Partial<ReferralAdminDetail> = {},
): ReferralAdminDetail {
  return {
    ...adminReferralItem(status),
    job_is_open: true,
    job_source: "Referral",
    candidate_record_id: "33333333-3333-4333-8333-333333333333",
    candidate_lifecycle_state: "Approved_Active",
    owning_referrer_account_id: null,
    forwarded_at: null,
    history: [
      {
        from_status: null,
        to_status: "Requested",
        actor_account_id: "22222222-2222-4222-8222-222222222222",
        actor_kind: "Candidate",
        created_at: "2026-11-18T09:00:00+00:00",
      },
    ],
    ...overrides,
  };
}

export function referrerReferral(
  status: ReferralStatus = "Sent_To_Referrer",
  overrides: Partial<ReferralReferrer> = {},
): ReferralReferrer {
  return {
    id: "ref-1",
    status,
    forwarded_at: "2026-11-19T09:00:00+00:00",
    job_id: "job-1",
    job_title: "Backend Engineer",
    job_company_name: "Acme",
    job_details_available: true,
    candidate_full_name: "Dana Haddad",
    candidate_details_available: true,
    ...overrides,
  };
}
