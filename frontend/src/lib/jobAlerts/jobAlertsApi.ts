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

/** The Stop_Link's answer: "stopped", or "invalid" for any link that cannot be used. */
export type StopResult = "stopped" | "invalid";

/**
 * Posts a Stop_Link token (job-alerts 4.2). The server answers 400 with the same
 * neutral body for every bad link (4.5); that is "invalid", not an error. Any
 * other failure (network, 5xx) is thrown, so the page can offer a retry.
 */
export async function stopJobAlerts(token: string): Promise<StopResult> {
  try {
    await api.post(`${AI}/job-alerts/stop`, { token });
    return "stopped";
  } catch (error) {
    const status = isAxiosError(error) ? error.response?.status : undefined;
    if (status === 400 || status === 422) return "invalid";
    throw error;
  }
}
