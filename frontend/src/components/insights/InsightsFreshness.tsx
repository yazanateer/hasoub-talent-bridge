import { useTranslation } from "react-i18next";

import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";

interface InsightsFreshnessProps {
  /** What the view was built from, already worded (for example "Open jobs counted: 4"). */
  basedOn: string;
  computedAt: string | null;
  updating: boolean;
  /** Whose wording: the Candidate page or the HL_Admin page. */
  scope: "candidate" | "admin";
}

/**
 * How many jobs an insights view was built from, when it was computed, and
 * whether it is being updated (skill-gap-insights 1.4, 4.7, 6.3). Text only.
 */
export function InsightsFreshness({
  basedOn,
  computedAt,
  updating,
  scope,
}: InsightsFreshnessProps) {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  return (
    <div
      data-testid="insights-freshness"
      className="text-muted-foreground flex flex-wrap gap-x-4 gap-y-1 text-sm"
    >
      <span className="tabular-nums">{basedOn}</span>
      {computedAt ? (
        <span className="tabular-nums">
          {t(`insights.${scope}.computedAt`, {
            date: formatDateTime(computedAt),
          })}
        </span>
      ) : (
        scope === "admin" && <span>{t("insights.admin.notComputed")}</span>
      )}
      {updating && (
        <span role="status" data-testid="insights-updating">
          {t(`insights.${scope}.updating`)}
        </span>
      )}
    </div>
  );
}
