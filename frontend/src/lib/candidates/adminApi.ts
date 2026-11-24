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

/** One page of `GET /admin/candidates` (ui-integration-and-demo-readiness 6.1). */
export interface CandidatePageAdmin {
  items: CandidateRecordAdmin[];
  next_cursor: string | null;
  total: number;
}

export interface CandidateListFilters {
  state?: LifecycleState;
  q?: string;
}

export async function fetchCandidatePage({
  state,
  q,
  limit,
  cursor,
}: CandidateListFilters & {
  limit?: number;
  cursor?: string | null;
}): Promise<CandidatePageAdmin> {
  const params: Record<string, string | number> = {};
  if (state) params.state = state;
  if (q) params.q = q;
  if (limit !== undefined) params.limit = limit;
  if (cursor) params.cursor = cursor;
  const { data } = await api.get<CandidatePageAdmin>(`${ADMIN}/candidates`, {
    params,
  });
  return data;
}

/** Total of Registered records; `limit=0` records no view (design D4). */
export async function fetchRegisteredCount(): Promise<number> {
  const page = await fetchCandidatePage({ state: "Registered", limit: 0 });
  return page.total;
}
