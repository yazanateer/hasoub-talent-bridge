import { useId } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { applicationErrorKey } from "@/lib/applications/errors";
import type {
  ApplicationCandidate,
  ApplicationStatus,
} from "@/lib/applications/schemas";
import { useChangeStatus } from "@/lib/applications/useCandidateApplications";

/** Statuses that end the application: offered as secondary actions. */
const SECONDARY: ReadonlySet<ApplicationStatus> = new Set([
  "Rejected",
  "Withdrawn",
  "Declined_By_Candidate",
]);

/**
 * The stage actions a Candidate may take next. The buttons come from the
 * server's ``allowed_statuses``; the Frontend holds no copy of the transition
 * table. ``Interested`` shows "I submitted my application"; ``Stale`` shows a
 * visible reactivation group; a terminal status shows nothing.
 */
export function ApplicationStatusActions({
  application,
}: {
  application: ApplicationCandidate;
}) {
  const { t } = useTranslation();
  const change = useChangeStatus();
  const headingId = useId();
  const stale = application.status === "Stale";

  if (application.allowed_statuses.length === 0) return null;

  const label = (status: ApplicationStatus) =>
    status === "Submitted" && application.status === "Interested"
      ? t("applications.iSubmitted")
      : t(`applications.report.${status}`);

  return (
    <div
      role="group"
      aria-labelledby={headingId}
      data-testid={stale ? "reactivation-actions" : "status-actions"}
      className={`flex flex-col gap-2 ${stale ? "rounded-lg border border-dashed p-3" : ""}`}
    >
      <p id={headingId} className="text-sm font-medium">
        {stale ? t("applications.reactivate") : t("applications.updateStatus")}
      </p>
      {stale && (
        <p className="text-muted-foreground text-sm">
          {t("applications.reactivateHint")}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        {application.allowed_statuses.map((status) => (
          <Button
            key={status}
            size="sm"
            variant={SECONDARY.has(status) ? "outline" : "default"}
            disabled={change.isPending}
            onClick={() =>
              change.mutate({ applicationId: application.id, status })
            }
          >
            {label(status)}
          </Button>
        ))}
      </div>
      {change.isError && (
        <p role="alert" className="text-destructive text-sm">
          {t(applicationErrorKey(change.error))}
        </p>
      )}
    </div>
  );
}
