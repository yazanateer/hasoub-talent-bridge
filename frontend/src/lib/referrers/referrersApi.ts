import { isAxiosError } from "axios";

import { api } from "@/lib/api";

/** identity-service behind the single public API origin. */
const IDENTITY = "/identity";

export const APPROVAL_STATES = [
  "Pending_Approval",
  "Approved",
  "Declined",
] as const;
export type ApprovalState = (typeof APPROVAL_STATES)[number];

/** Body of profile submission and update (ReferrerProfileIn). */
export interface ReferrerProfileInput {
  full_name: string;
  company_name: string;
  job_title: string;
  profile_url: string | null;
}

/** The Referrer's own view (ReferrerProfileSelf). */
export interface ReferrerProfile extends ReferrerProfileInput {
  approval_state: ApprovalState;
  decline_message: string | null;
  created_at: string;
  updated_at: string;
}

/** The HL_Admin view (ReferrerProfileAdmin). */
export interface ReferrerProfileAdmin extends ReferrerProfileInput {
  account_id: string;
  email: string;
  approval_state: ApprovalState;
  decline_message: string | null;
  created_at: string;
  decided_at: string | null;
  decided_by: string | null;
}

/** The caller's own profile, or null when none was submitted yet (404). */
export async function fetchOwnReferrerProfile(): Promise<ReferrerProfile | null> {
  try {
    const { data } = await api.get<ReferrerProfile>(
      `${IDENTITY}/referrers/me/profile`,
    );
    return data;
  } catch (error) {
    if (isAxiosError(error) && error.response?.status === 404) return null;
    throw error;
  }
}

export async function submitReferrerProfile(
  body: ReferrerProfileInput,
): Promise<ReferrerProfile> {
  const { data } = await api.post<ReferrerProfile>(
    `${IDENTITY}/referrers/me/profile`,
    body,
  );
  return data;
}

export async function updateReferrerProfile(
  body: ReferrerProfileInput,
): Promise<ReferrerProfile> {
  const { data } = await api.put<ReferrerProfile>(
    `${IDENTITY}/referrers/me/profile`,
    body,
  );
  return data;
}

export async function fetchApprovalQueue(): Promise<ReferrerProfileAdmin[]> {
  const { data } = await api.get<ReferrerProfileAdmin[]>(
    `${IDENTITY}/admin/referrers/queue`,
  );
  return data;
}

export async function approveReferrer(
  accountId: string,
): Promise<ReferrerProfileAdmin> {
  const { data } = await api.post<ReferrerProfileAdmin>(
    `${IDENTITY}/admin/referrers/${accountId}/approve`,
  );
  return data;
}

export async function declineReferrer(
  accountId: string,
  message: string,
): Promise<ReferrerProfileAdmin> {
  const { data } = await api.post<ReferrerProfileAdmin>(
    `${IDENTITY}/admin/referrers/${accountId}/decline`,
    { message },
  );
  return data;
}
