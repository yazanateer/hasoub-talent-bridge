import { useTranslation } from "react-i18next";

import type { JobStatus } from "@/lib/jobs/jobsApi";

const TONE: Record<JobStatus, string> = {
  Open: "bg-primary/10 text-primary",
  Paused: "bg-muted text-foreground",
  Closed: "bg-destructive/10 text-destructive",
};

export function JobStatusBadge({ status }: { status: JobStatus }) {
  const { t } = useTranslation();
  return (
    <span
      data-testid="job-status"
      className={`inline-flex w-fit rounded-md px-2 py-0.5 text-xs font-medium ${TONE[status]}`}
    >
      {t(`jobs.status.${status}`)}
    </span>
  );
}
