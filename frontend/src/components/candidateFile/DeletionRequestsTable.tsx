import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import {
  DELETION_ERRORS,
  type DeletionRequestAdmin,
  errorMessage,
} from "@/lib/candidateFile/candidateFileApi";
import {
  useFulfilDeletion,
  useRetryDeletion,
} from "@/lib/candidateFile/useDeletion";
import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";

const RETRYABLE = new Set(["Erasing", "Completed_Pending_Downstream"]);

/** Deletion requests with the Fulfil and Retry actions. HL_Admin only. */
export function DeletionRequestsTable({
  requests,
}: {
  requests: DeletionRequestAdmin[];
}) {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  const fulfil = useFulfilDeletion();
  const retry = useRetryDeletion();
  const busy = fulfil.isPending || retry.isPending;
  const failure = fulfil.error ?? retry.error;
  const failureMessage = failure
    ? errorMessage("deletion", DELETION_ERRORS, failure)
    : null;

  if (requests.length === 0) {
    return <p>{t("deletion.admin.empty")}</p>;
  }

  return (
    <div className="flex flex-col gap-3">
      {failureMessage && (
        <p role="alert" className="text-destructive text-sm">
          {t(failureMessage.key, {
            status: failureMessage.values?.status
              ? t(`deletion.status.${failureMessage.values.status}`)
              : "",
          })}
        </p>
      )}
      <table className="w-full text-start text-sm">
        <thead>
          <tr className="border-b">
            <th className="py-1 pe-4 text-start">
              {t("deletion.admin.columns.record")}
            </th>
            <th className="py-1 pe-4 text-start">
              {t("deletion.admin.columns.status")}
            </th>
            <th className="py-1 pe-4 text-start">
              {t("deletion.admin.columns.requestedAt")}
            </th>
            <th className="py-1 pe-4 text-start">
              {t("deletion.admin.columns.updatedAt")}
            </th>
            <th className="py-1 text-start">
              {t("deletion.admin.columns.actions")}
            </th>
          </tr>
        </thead>
        <tbody>
          {requests.map((request) => (
            <tr
              key={request.id}
              data-testid="deletion-request"
              className="border-b align-top"
            >
              <td className="py-1 pe-4">
                <bdi>{request.record_id}</bdi>
              </td>
              <td className="py-1 pe-4">
                {t(`deletion.status.${request.status}`)}
                {request.last_error_code && (
                  <p className="text-muted-foreground text-xs">
                    {t("deletion.admin.lastError", {
                      code: request.last_error_code,
                    })}
                  </p>
                )}
              </td>
              <td className="py-1 pe-4">
                {formatDateTime(request.requested_at)}
              </td>
              <td className="py-1 pe-4">
                {formatDateTime(request.updated_at)}
              </td>
              <td className="py-1">
                {request.status === "Requested" && (
                  <Button
                    type="button"
                    size="sm"
                    variant="destructive"
                    disabled={busy}
                    onClick={() =>
                      void fulfil.mutateAsync(request.id).catch(() => undefined)
                    }
                  >
                    {fulfil.isPending
                      ? t("deletion.admin.working")
                      : t("deletion.admin.fulfil")}
                  </Button>
                )}
                {RETRYABLE.has(request.status) && (
                  <Button
                    type="button"
                    size="sm"
                    variant="outline"
                    disabled={busy}
                    onClick={() =>
                      void retry.mutateAsync(request.id).catch(() => undefined)
                    }
                  >
                    {retry.isPending
                      ? t("deletion.admin.working")
                      : t("deletion.admin.retry")}
                  </Button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
