import { isAxiosError } from "axios";

import { api } from "@/lib/api";
import {
  type ReferralAdminDetail,
  type ReferralAdminFilters,
  type ReferralAdminPage,
  type ReferralCandidate,
  type ReferralCandidatePage,
  type ReferralHistoryCandidate,
  type ReferralOutcome,
  type ReferralReferrer,
  type ReferralReferrerPage,
  type ReferralStatus,
  referralAdminDetailSchema,
  referralAdminPageSchema,
  referralCandidatePageSchema,
  referralCandidateSchema,
  referralHistoryCandidateSchema,
  referralReferrerPageSchema,
  referralReferrerSchema,
} from "@/lib/referrals/schemas";

/** application-service behind the single public API origin. */
const APPLICATIONS = "/applications";
const CANDIDATE = `${APPLICATIONS}/candidate/referral-requests`;
const ADMIN = `${APPLICATIONS}/admin/referral-requests`;
const REFERRER = `${APPLICATIONS}/referrer/referral-requests`;

/** The admin queue page size (requirement 12.7). */
export const ADMIN_REFERRAL_PAGE_SIZE = 20;

// -- Candidate --------------------------------------------------------------------

/** Request a referral. Sends only the job and the Consent_Acknowledgement. */
export async function createReferralRequest(
  jobId: string,
): Promise<ReferralCandidate> {
  const { data } = await api.post<unknown>(CANDIDATE, {
    job_id: jobId,
    consent_acknowledgement: true,
  });
  return referralCandidateSchema.parse(data);
}

export async function fetchOwnReferralRequests(
  cursor: string | null,
): Promise<ReferralCandidatePage> {
  const { data } = await api.get<unknown>(CANDIDATE, {
    params: cursor ? { cursor } : undefined,
  });
  return referralCandidatePageSchema.parse(data);
}

/** The caller's request for a job, or ``null`` when there is none (404). */
export async function fetchOwnReferralRequestForJob(
  jobId: string,
): Promise<ReferralCandidate | null> {
  try {
    const { data } = await api.get<unknown>(`${CANDIDATE}/by-job/${jobId}`);
    return referralCandidateSchema.parse(data);
  } catch (error) {
    if (isAxiosError(error) && error.response?.status === 404) return null;
    throw error;
  }
}

export async function fetchOwnReferralRequest(
  requestId: string,
): Promise<ReferralCandidate> {
  const { data } = await api.get<unknown>(`${CANDIDATE}/${requestId}`);
  return referralCandidateSchema.parse(data);
}

export async function fetchOwnReferralHistory(
  requestId: string,
): Promise<ReferralHistoryCandidate[]> {
  const { data } = await api.get<unknown>(`${CANDIDATE}/${requestId}/history`);
  return referralHistoryCandidateSchema.array().parse(data);
}

// -- HL_Admin ---------------------------------------------------------------------

export async function fetchAdminReferralRequests(
  filters: ReferralAdminFilters,
  cursor: string | null,
): Promise<ReferralAdminPage> {
  const params: Record<string, string | number> = {
    limit: ADMIN_REFERRAL_PAGE_SIZE,
  };
  for (const [key, value] of Object.entries(filters)) {
    if (value) params[key] = value as string;
  }
  if (cursor) params.cursor = cursor;
  const { data } = await api.get<unknown>(ADMIN, { params });
  return referralAdminPageSchema.parse(data);
}

export async function fetchAdminReferralRequest(
  requestId: string,
): Promise<ReferralAdminDetail> {
  const { data } = await api.get<unknown>(`${ADMIN}/${requestId}`);
  return referralAdminDetailSchema.parse(data);
}

export async function forwardReferralRequest(
  requestId: string,
): Promise<ReferralAdminDetail> {
  const { data } = await api.post<unknown>(`${ADMIN}/${requestId}/forward`);
  return referralAdminDetailSchema.parse(data);
}

export async function declineReferralRequest(
  requestId: string,
): Promise<ReferralAdminDetail> {
  const { data } = await api.post<unknown>(`${ADMIN}/${requestId}/decline`);
  return referralAdminDetailSchema.parse(data);
}

// -- Referrer ---------------------------------------------------------------------

export async function fetchReferrerReferralRequests(
  status: ReferralStatus | undefined,
  cursor: string | null,
): Promise<ReferralReferrerPage> {
  const params: Record<string, string> = {};
  if (status) params.status = status;
  if (cursor) params.cursor = cursor;
  const { data } = await api.get<unknown>(REFERRER, { params });
  return referralReferrerPageSchema.parse(data);
}

export async function fetchReferrerReferralRequest(
  requestId: string,
): Promise<ReferralReferrer> {
  const { data } = await api.get<unknown>(`${REFERRER}/${requestId}`);
  return referralReferrerSchema.parse(data);
}

export async function respondToReferralRequest(
  requestId: string,
  outcome: ReferralOutcome,
): Promise<ReferralReferrer> {
  const { data } = await api.post<unknown>(`${REFERRER}/${requestId}/respond`, {
    outcome,
  });
  return referralReferrerSchema.parse(data);
}
