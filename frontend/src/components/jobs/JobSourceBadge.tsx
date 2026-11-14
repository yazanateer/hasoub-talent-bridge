import { useTranslation } from "react-i18next";

import type { JobSource } from "@/lib/jobs/jobsApi";

export function JobSourceBadge({ source }: { source: JobSource }) {
  const { t } = useTranslation();
  return (
    <span className="bg-secondary text-secondary-foreground inline-flex w-fit rounded-md px-2 py-0.5 text-xs font-medium">
      {t(`jobs.source.${source}`)}
    </span>
  );
}
