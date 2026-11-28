import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { AuthLink } from "@/components/auth/AuthLink";
import { AuthCard } from "@/components/layout/AuthCard";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { forgetStop, stopOnce } from "@/lib/jobAlerts/stopOnce";
import { ACCOUNT_PATH } from "@/lib/routes/routes";

type Status = "pending" | "stopped" | "invalid" | "unavailable";

/**
 * Opens `/job-alerts/stop?token=…` from a Job_Alert email (job-alerts 4.2, 4.5).
 * No sign-in. The page posts the token once on load: merely fetching the link
 * (a mail scanner) changes nothing. Every unusable link, a missing token
 * included, gets the same neutral message, which says nothing about any account.
 */
export function JobAlertStopPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const token = params.get("token")?.trim() ?? "";
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{
    key: string;
    status: Exclude<Status, "pending">;
  } | null>(null);
  const requestKey = `${token}#${attempt}`;

  useEffect(() => {
    if (!token) return;
    let active = true;
    stopOnce(token).then(
      (outcome) => {
        if (active) setResult({ key: requestKey, status: outcome });
      },
      () => {
        if (active) setResult({ key: requestKey, status: "unavailable" });
      },
    );
    return () => {
      active = false;
    };
  }, [token, requestKey]);

  const status: Status = !token
    ? "invalid"
    : result?.key === requestKey
      ? result.status
      : "pending";

  const retry = () => {
    forgetStop(token);
    setAttempt((value) => value + 1);
  };

  return (
    <AuthCard
      title={t("jobAlerts.stop.title")}
      footer={
        <AuthLink to={ACCOUNT_PATH}>{t("jobAlerts.stop.accountLink")}</AuthLink>
      }
    >
      {status === "pending" && (
        <LoadingState
          label={t("jobAlerts.stop.pending")}
          testId="stop-pending"
        />
      )}
      {status === "stopped" && (
        <div className="flex flex-col gap-2" data-testid="stop-stopped">
          <p role="status" className="font-medium">
            {t("jobAlerts.stop.stopped")}
          </p>
          <p className="text-muted-foreground text-sm">
            {t("jobAlerts.stop.stoppedHint")}
          </p>
        </div>
      )}
      {status === "invalid" && (
        <p role="alert" data-testid="stop-invalid">
          {t("jobAlerts.stop.invalid")}
        </p>
      )}
      {status === "unavailable" && (
        <ErrorState
          message={t("jobAlerts.stop.unavailable")}
          onRetry={retry}
          testId="stop-unavailable"
        />
      )}
    </AuthCard>
  );
}

export default JobAlertStopPage;
