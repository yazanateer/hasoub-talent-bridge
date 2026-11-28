import { useTranslation } from "react-i18next";

import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";
import { useCandidateJobAlerts } from "@/lib/jobAlerts/useJobAlerts";

interface JobAlertAdminCardProps {
  recordId: string;
}

/**
 * "Job alerts: on / off · last sent" on the HL_Admin's candidate record
 * (job-alerts 6.1). Read only: there is nothing to change here (6.2).
 */
export function JobAlertAdminCard({ recordId }: JobAlertAdminCardProps) {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  const alerts = useCandidateJobAlerts(recordId);

  let line: string;
  if (alerts.isPending) {
    line = t("jobAlerts.admin.loading");
  } else if (alerts.isError) {
    line = t("jobAlerts.admin.unavailable");
  } else {
    const state = t(
      alerts.data.enabled ? "jobAlerts.admin.on" : "jobAlerts.admin.off",
    );
    const sent = alerts.data.last_sent_at
      ? t("jobAlerts.admin.lastSent", {
          date: formatDateTime(alerts.data.last_sent_at),
        })
      : t("jobAlerts.admin.neverSent");
    line = t("jobAlerts.admin.line", { state, sent });
  }

  return (
    <section
      aria-labelledby="record-job-alerts"
      data-testid="job-alerts-admin"
      className="bg-card flex flex-col gap-1 rounded-lg border p-4"
    >
      <h2 id="record-job-alerts" className="font-semibold">
        {t("jobAlerts.admin.title")}
      </h2>
      <p
        className={alerts.isError ? "text-muted-foreground text-sm" : "text-sm"}
        aria-live="polite"
      >
        {line}
      </p>
    </section>
  );
}
