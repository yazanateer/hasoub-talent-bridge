import { api } from "@/lib/api";
import type { EmploymentType, Page, Seniority } from "@/lib/jobs/jobsApi";

/** job-service behind the single public API origin; no session needed. */
const PUBLIC = "/jobs/public/jobs";

/** JobPublicListItem: one card on the Public_Job_Board (public-job-board 1.2). */
export interface PublicJobCard {
  id: string;
  title: string;
  company_name: string;
  location: string;
  is_remote: boolean;
  seniority: Seniority;
  expiry_date: string;
  referral_available: boolean;
}

/** JobPublicRead: one Open_Job's Public_Job_Fields (public-job-board 2.1). */
export interface PublicJob extends PublicJobCard {
  employment_type: EmploymentType;
  description: string;
  required_skills: string[];
}

export interface PublicJobFilters {
  q?: string;
  location?: string;
  is_remote?: boolean;
  seniority?: Seniority;
}

function params(
  filters: PublicJobFilters,
  cursor: string | null | undefined,
): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [key, value] of Object.entries(filters)) {
    if (value === undefined || value === null || value === "") continue;
    out[key] = String(value);
  }
  if (cursor) out.cursor = cursor;
  return out;
}

export async function fetchPublicJobs(
  filters: PublicJobFilters,
  cursor?: string | null,
): Promise<Page<PublicJobCard>> {
  const { data } = await api.get<Page<PublicJobCard>>(PUBLIC, {
    params: params(filters, cursor),
  });
  return data;
}

export async function fetchPublicJob(jobId: string): Promise<PublicJob> {
  const { data } = await api.get<PublicJob>(`${PUBLIC}/${jobId}`);
  return data;
}
