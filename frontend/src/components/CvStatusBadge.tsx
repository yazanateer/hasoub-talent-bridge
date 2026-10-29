import { useTranslation } from "react-i18next";

import type { ParseStatus } from "@/lib/cv/cvApi";

const TONE: Record<ParseStatus, string> = {
  Uploaded: "bg-muted text-foreground",
  Parsing: "bg-muted text-foreground",
  Parsed: "bg-secondary text-secondary-foreground",
  Confirmed: "bg-primary text-primary-foreground",
  Failed: "bg-destructive/10 text-destructive",
};

/** The Parse_Status of a CV version, with a short explanation. */
export function CvStatusBadge({ status }: { status: ParseStatus }) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-1">
      <p>
        <span className="font-medium">{t("cv.status.label")}</span>{" "}
        <span
          data-testid="cv-parse-status"
          className={`rounded-md px-2 py-0.5 text-sm ${TONE[status]}`}
        >
          {t(`cv.status.${status}`)}
        </span>
      </p>
      <p className="text-muted-foreground text-sm">
        {t(`cv.statusHelp.${status}`)}
      </p>
    </div>
  );
}
