import { isAxiosError } from "axios";

import { api } from "@/lib/api";

const AI = "/ai";

/** JobAlertSettingSelf: the Candidate's own Alert_Setting (job-alerts 4.1). */
export interface JobAlertSetting {
  enabled: boolean;
}

/** JobAlertSettingAdmin: what an HL_Admin sees on a record (6.1); read only (6.2). */
export interface CandidateJobAlerts {
  enabled: boolean;
  last_sent_at: string | null;
}

export async function fetchJobAlertSetting(): Promise<JobAlertSetting> {
  const { data } = await api.get<JobAlertSetting>(
    `${AI}/candidate/job-alerts/setting`,
  );
  return data;
}

export async function updateJobAlertSetting(
  enabled: boolean,
): Promise<JobAlertSetting> {
  const { data } = await api.put<JobAlertSetting>(
    `${AI}/candidate/job-alerts/setting`,
    { enabled },
  );
  return data;
}

export async function fetchCandidateJobAlerts(
  recordId: string,
): Promise<CandidateJobAlerts> {
  const { data } = await api.get<CandidateJobAlerts>(
    `${AI}/admin/job-alerts/candidates/${encodeURIComponent(recordId)}`,
  );
  return data;
}

/** 404 from the change: the Candidate has no confirmed CV yet, so no record. */
export function isNoRecordYet(error: unknown): boolean {
  return isAxiosError(error) && error.response?.status === 404;
}
