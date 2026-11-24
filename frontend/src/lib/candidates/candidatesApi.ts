import { isAxiosError } from "axios";

import { api } from "@/lib/api";

/** candidate-service behind the single public API origin. */
const CANDIDATES = "/candidates";

export const LIFECYCLE_STATES = [
  "Registered",
  "Under_Review",
  "One_on_One_Scheduled",
  "Approved_Active",
  "Placed",
  "Declined",
] as const;
export type LifecycleState = (typeof LIFECYCLE_STATES)[number];

/** States in which a candidate may still edit their profile. */
export const EDITABLE_STATES: ReadonlySet<LifecycleState> = new Set([
  "Registered",
  "Under_Review",
  "One_on_One_Scheduled",
]);

export interface CandidateProfile {
  full_name: string;
  contact_email: string;
  phone_number: string;
  location: string;
  years_experience: number;
  desired_title?: string | null;
  key_skills?: string[] | null;
  preferred_languages?: string[] | null;
  profile_url?: string | null;
  summary?: string | null;
}

/** The candidate's own view (CandidateRecordSelf). */
export interface CandidateRecord extends CandidateProfile {
  id: string;
  lifecycle_state: LifecycleState;
  decline_message: string | null;
  created_at: string;
  updated_at: string;
}

/** The current candidate's record, or null when the account has not registered. */
export async function fetchOwnRecord(): Promise<CandidateRecord | null> {
  try {
    const { data } = await api.get<CandidateRecord>(
      `${CANDIDATES}/candidates/me`,
    );
    return data;
  } catch (error) {
    if (isAxiosError(error) && error.response?.status === 404) return null;
    throw error;
  }
}

export async function registerCandidate(
  profile: CandidateProfile,
): Promise<CandidateRecord> {
  const { data } = await api.post<CandidateRecord>(
    `${CANDIDATES}/candidates`,
    profile,
  );
  return data;
}

export async function updateOwnProfile(
  profile: CandidateProfile,
): Promise<CandidateRecord> {
  const { data } = await api.put<CandidateRecord>(
    `${CANDIDATES}/candidates/me/profile`,
    profile,
  );
  return data;
}

interface ErrorEnvelope {
  error?: {
    code?: string;
    fields?: string[];
    earliest_permitted_at?: string;
    current_status?: string;
  };
}

/** The backend error envelope's body, if the error carries one. */
export function errorBody(error: unknown): ErrorEnvelope["error"] | undefined {
  if (!isAxiosError(error)) return undefined;
  const body = error.response?.data as ErrorEnvelope | undefined;
  return typeof body === "object" && body !== null ? body.error : undefined;
}
