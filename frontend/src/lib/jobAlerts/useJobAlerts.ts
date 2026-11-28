import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type JobAlertSetting,
  fetchCandidateJobAlerts,
  fetchJobAlertSetting,
  updateJobAlertSetting,
} from "@/lib/jobAlerts/jobAlertsApi";

export const JOB_ALERT_SETTING_QUERY_KEY = ["job-alerts", "setting"] as const;

const candidateKey = (recordId: string) =>
  ["job-alerts", "admin", recordId] as const;

/** The Candidate's own setting and its change (job-alerts 4.1). */
export function useJobAlertSetting() {
  const client = useQueryClient();
  const setting = useQuery({
    queryKey: JOB_ALERT_SETTING_QUERY_KEY,
    queryFn: fetchJobAlertSetting,
  });
  const change = useMutation({
    mutationFn: (enabled: boolean) => updateJobAlertSetting(enabled),
    onSuccess: (saved: JobAlertSetting) => {
      client.setQueryData(JOB_ALERT_SETTING_QUERY_KEY, saved);
    },
  });
  return { setting, change };
}

/** An HL_Admin's read of a Candidate's alerts (6.1). */
export function useCandidateJobAlerts(recordId: string) {
  return useQuery({
    queryKey: candidateKey(recordId),
    queryFn: () => fetchCandidateJobAlerts(recordId),
    enabled: recordId.length > 0,
    retry: false,
  });
}
