import { useId } from "react";
import { useTranslation } from "react-i18next";

import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { isNoRecordYet } from "@/lib/jobAlerts/jobAlertsApi";
import { useJobAlertSetting } from "@/lib/jobAlerts/useJobAlerts";

/**
 * The Candidate's Alert_Setting on the account page (job-alerts 4.1): one
 * checkbox, saved as soon as it changes, with what the alerts are.
 */
export function JobAlertSettingPanel() {
  const { t } = useTranslation();
  const id = useId();
  const { setting, change } = useJobAlertSetting();

  return (
    <Panel title={t("jobAlerts.setting.title")} testId="job-alert-setting">
      {setting.isPending ? (
        <LoadingState />
      ) : setting.isError ? (
        <ErrorState
          message={t("jobAlerts.setting.loadError")}
          onRetry={() => void setting.refetch()}
        />
      ) : (
        <div className="flex flex-col gap-2">
          <label htmlFor={id} className="flex items-start gap-3 text-sm">
            <input
              id={id}
              type="checkbox"
              className="mt-0.5 size-4"
              checked={setting.data.enabled}
              disabled={change.isPending}
              aria-describedby={`${id}-help`}
              onChange={(event) =>
                change.mutate(event.target.checked, {
                  onError: () => undefined,
                })
              }
            />
            <span className="font-medium">{t("jobAlerts.setting.label")}</span>
          </label>
          <p id={`${id}-help`} className="text-muted-foreground ps-7 text-sm">
            {t("jobAlerts.setting.help")}
          </p>
          {change.isError ? (
            <p role="alert" className="text-destructive ps-7 text-sm">
              {t(
                isNoRecordYet(change.error)
                  ? "jobAlerts.setting.notYet"
                  : "jobAlerts.setting.saveError",
              )}
            </p>
          ) : null}
        </div>
      )}
    </Panel>
  );
}
