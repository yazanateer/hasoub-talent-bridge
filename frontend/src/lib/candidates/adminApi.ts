import { api } from "@/lib/api";
import type {
  CandidateProfile,
  LifecycleState,
} from "@/lib/candidates/candidatesApi";

const ADMIN = "/candidates/admin";

/** The HL_Admin view of a record (CandidateRecordAdmin). */
export interface CandidateRecordAdmin extends CandidateProfile {
  id: string;
  account_identifier: string;
  is_current: boolean;
  lifecycle_state: LifecycleState;
  decline_message: string | null;
  declined_at: string | null;
  created_at: string;
  updated_at: string;
}

export async function fetchReviewQueue(): Promise<CandidateRecordAdmin[]> {
  const { data } = await api.get<CandidateRecordAdmin[]>(
    `${ADMIN}/review-queue`,
  );
  return data;
}

export async function fetchCandidateAdmin(
  recordId: string,
): Promise<CandidateRecordAdmin> {
  const { data } = await api.get<CandidateRecordAdmin>(
    `${ADMIN}/candidates/${recordId}`,
  );
  return data;
}

export async function moveToReview(
  recordId: string,
): Promise<CandidateRecordAdmin> {
  const { data } = await api.post<CandidateRecordAdmin>(
    `${ADMIN}/candidates/${recordId}/review`,
  );
  return data;
}

export async function approveCandidate(
  recordId: string,
): Promise<CandidateRecordAdmin> {
  const { data } = await api.post<CandidateRecordAdmin>(
    `${ADMIN}/candidates/${recordId}/approve`,
  );
  return data;
}

export async function declineCandidate(
  recordId: string,
  message: string,
): Promise<CandidateRecordAdmin> {
  const { data } = await api.post<CandidateRecordAdmin>(
    `${ADMIN}/candidates/${recordId}/decline`,
    { message },
  );
  return data;
}
