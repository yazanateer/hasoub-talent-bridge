import { useTranslation } from "react-i18next";

import { StatusBadge } from "@/components/patterns/StatusBadge";
import type { ParseStatus } from "@/lib/cv/cvApi";

/** The Parse_Status of a CV version, with a short explanation. */
export function CvStatusBadge({ status }: { status: ParseStatus }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-1">
      <p className="flex flex-wrap items-center gap-2">
        <span className="font-medium">{t("cv.status.label")}</span>
        <StatusBadge kind="cv" value={status} testId="cv-parse-status" />
      </p>
      <p className="text-muted-foreground text-sm">
        {t(`cv.statusHelp.${status}`)}
      </p>
    </div>
  );
}
