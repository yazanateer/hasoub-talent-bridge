import { isAxiosError } from "axios";

import { api } from "@/lib/api";
import {
  type AdminApplicationFilters,
  type AdminApplicationPage,
  type ApplicationAdminDetail,
  type ApplicationCandidate,
  type ApplicationStatus,
  type ApplyResult,
  type CandidateApplicationPage,
  adminPageSchema,
  applicationAdminDetailSchema,
  applicationCandidateSchema,
  applyResultSchema,
  candidatePageSchema,
} from "@/lib/applications/schemas";

/** application-service behind the single public API origin. */
const APPLICATIONS = "/applications";
const CANDIDATE = `${APPLICATIONS}/candidate/applications`;
const ADMIN = `${APPLICATIONS}/admin/applications`;

// -- Candidate ------------------------------------------------------------------

/** Apply: records Interested and returns the job's external link. */
export async function applyToJob(jobId: string): Promise<ApplyResult> {
  const { data } = await api.post<unknown>(CANDIDATE, { job_id: jobId });
  return applyResultSchema.parse(data);
}

export async function fetchOwnApplications(
  cursor: string | null,
): Promise<CandidateApplicationPage> {
  const { data } = await api.get<unknown>(CANDIDATE, {
    params: cursor ? { cursor } : undefined,
  });
  return candidatePageSchema.parse(data);
}

/** The caller's application for a job, or ``null`` when there is none (404). */
export async function fetchOwnApplicationForJob(
  jobId: string,
): Promise<ApplicationCandidate | null> {
  try {
    const { data } = await api.get<unknown>(`${CANDIDATE}/by-job/${jobId}`);
    return applicationCandidateSchema.parse(data);
  } catch (error) {
    if (isAxiosError(error) && error.response?.status === 404) return null;
    throw error;
  }
}

export async function reportOwnStatus(
  applicationId: string,
  status: ApplicationStatus,
): Promise<ApplicationCandidate> {
  const { data } = await api.post<unknown>(
    `${CANDIDATE}/${applicationId}/status`,
    { status },
  );
  return applicationCandidateSchema.parse(data);
}

// -- HL_Admin -------------------------------------------------------------------

export async function fetchAdminApplications(
  filters: AdminApplicationFilters,
  cursor: string | null,
): Promise<AdminApplicationPage> {
  const params: Record<string, string | boolean> = {};
  if (filters.status) params.status = filters.status;
  if (filters.job_id) params.job_id = filters.job_id;
  if (filters.needs_attention) params.needs_attention = true;
  if (cursor) params.cursor = cursor;
  const { data } = await api.get<unknown>(ADMIN, { params });
  return adminPageSchema.parse(data);
}

export async function fetchAdminApplication(
  applicationId: string,
): Promise<ApplicationAdminDetail> {
  const { data } = await api.get<unknown>(`${ADMIN}/${applicationId}`);
  return applicationAdminDetailSchema.parse(data);
}

export async function overrideApplicationStatus(
  applicationId: string,
  status: ApplicationStatus,
): Promise<ApplicationAdminDetail> {
  const { data } = await api.post<unknown>(
    `${ADMIN}/${applicationId}/override`,
    { status },
  );
  return applicationAdminDetailSchema.parse(data);
}
