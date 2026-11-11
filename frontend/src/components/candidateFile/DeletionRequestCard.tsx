import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ConfirmDeletionPanel } from "@/components/candidateFile/ConfirmDeletionPanel";
import { Button } from "@/components/ui/button";
import {
  DELETION_ERRORS,
  type DeletionRequestSelf,
  errorMessage,
} from "@/lib/candidateFile/candidateFileApi";
import {
  useCancelDeletion,
  useRequestDeletion,
} from "@/lib/candidateFile/useDeletion";
import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";

/** The Candidate's own deletion request: ask, see its status, cancel while Requested. */
export function DeletionRequestCard({
  request,
}: {
  request: DeletionRequestSelf | null;
}) {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  const ask = useRequestDeletion();
  const cancel = useCancelDeletion();
  const [confirming, setConfirming] = useState(false);
  const failure = ask.error ?? cancel.error;
  const failureMessage = failure
    ? errorMessage("deletion", DELETION_ERRORS, failure)
    : null;

  return (
    <section className="flex flex-col gap-3 rounded-lg border p-4">
      <h2 className="text-lg font-semibold">{t("deletion.self.title")}</h2>
      {failureMessage && (
        <p role="alert" className="text-destructive text-sm">
          {t(failureMessage.key, {
            status: failureMessage.values?.status
              ? t(`deletion.status.${failureMessage.values.status}`)
              : "",
          })}
        </p>
      )}
      {request ? (
        <>
          <p data-testid="deletion-status">
            {t("deletion.self.statusLabel", {
              status: t(`deletion.status.${request.status}`),
            })}
          </p>
          <p className="text-muted-foreground text-sm">
            {t("deletion.self.requestedAt", {
              date: formatDateTime(request.requested_at),
            })}
          </p>
          {request.status === "Requested" && (
            <Button
              type="button"
              variant="outline"
              className="self-start"
              disabled={cancel.isPending}
              onClick={() => void cancel.mutateAsync().catch(() => undefined)}
            >
              {cancel.isPending
                ? t("deletion.self.cancelling")
                : t("deletion.self.cancel")}
            </Button>
          )}
        </>
      ) : confirming ? (
        <ConfirmDeletionPanel
          pending={ask.isPending}
          onBack={() => setConfirming(false)}
          onConfirm={async () => {
            await ask.mutateAsync();
            setConfirming(false);
          }}
        />
      ) : (
        <>
          <p className="text-muted-foreground">{t("deletion.self.intro")}</p>
          <Button
            type="button"
            variant="destructive"
            className="self-start"
            onClick={() => setConfirming(true)}
          >
            {t("deletion.self.request")}
          </Button>
        </>
      )}
    </section>
  );
}
