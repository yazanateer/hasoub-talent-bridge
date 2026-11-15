import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { applicationErrorKey } from "@/lib/applications/errors";
import {
  type ApplicationStatus,
  REQUESTABLE_STATUSES,
} from "@/lib/applications/schemas";
import { useOverrideStatus } from "@/lib/applications/useAdminApplications";

interface OverrideControlProps {
  applicationId: string;
  currentStatus: ApplicationStatus;
}

/**
 * HL_Admin override: pick any status other than the current one, then confirm
 * in a dialog that names the old and the new status. Nothing is sent until the
 * admin confirms.
 */
export function OverrideControl({
  applicationId,
  currentStatus,
}: OverrideControlProps) {
  const { t } = useTranslation();
  const override = useOverrideStatus();
  const selectId = useId();
  const titleId = useId();
  const bodyId = useId();
  const [target, setTarget] = useState<ApplicationStatus | "">("");
  const [confirming, setConfirming] = useState(false);
  const targets = REQUESTABLE_STATUSES.filter(
    (status) => status !== currentStatus,
  );

  const confirm = () => {
    if (target === "") return;
    override.mutate(
      { applicationId, status: target },
      {
        onSettled: () => {
          setConfirming(false);
          setTarget("");
        },
      },
    );
  };

  return (
    <div className="flex flex-col gap-1">
      <div className="flex flex-wrap items-center gap-2">
        <label htmlFor={selectId} className="sr-only">
          {t("applications.override.newStatus")}
        </label>
        <select
          id={selectId}
          value={target}
          onChange={(event) =>
            setTarget(event.target.value as ApplicationStatus | "")
          }
          className="bg-background h-8 rounded-lg border px-2 text-sm"
        >
          <option value="">{t("applications.override.choose")}</option>
          {targets.map((status) => (
            <option key={status} value={status}>
              {t(`applications.status.${status}`)}
            </option>
          ))}
        </select>
        <Button
          size="sm"
          variant="outline"
          disabled={target === "" || override.isPending}
          onClick={() => setConfirming(true)}
        >
          {t("applications.override.action")}
        </Button>
      </div>
      {override.isError && (
        <p role="alert" className="text-destructive text-sm">
          {t(applicationErrorKey(override.error))}
        </p>
      )}
      {confirming && target !== "" && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div
            role="alertdialog"
            aria-modal="true"
            aria-labelledby={titleId}
            aria-describedby={bodyId}
            className="bg-background flex w-full max-w-md flex-col gap-4 rounded-lg border p-6 text-start shadow-lg"
          >
            <h2 id={titleId} className="text-lg font-semibold">
              {t("applications.override.confirmTitle")}
            </h2>
            <p id={bodyId}>
              {t("applications.override.confirmBody", {
                from: t(`applications.status.${currentStatus}`),
                to: t(`applications.status.${target}`),
              })}
            </p>
            <div className="flex flex-wrap justify-end gap-2">
              <Button
                variant="outline"
                disabled={override.isPending}
                onClick={() => setConfirming(false)}
              >
                {t("applications.override.cancel")}
              </Button>
              <Button disabled={override.isPending} onClick={confirm}>
                {t("applications.override.confirm")}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
