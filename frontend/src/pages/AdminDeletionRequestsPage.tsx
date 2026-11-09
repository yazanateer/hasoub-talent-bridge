import { useState } from "react";
import { useTranslation } from "react-i18next";

import { DeletionRequestsTable } from "@/components/candidateFile/DeletionRequestsTable";
import {
  DELETION_STATUSES,
  type DeletionStatus,
} from "@/lib/candidateFile/candidateFileApi";
import { useDeletionRequests } from "@/lib/candidateFile/useDeletion";

/** HL_Admin list of Deletion_Requests with fulfil and retry (Requirement 16.5). */
export function AdminDeletionRequestsPage() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<DeletionStatus | null>("Requested");
  const requests = useDeletionRequests(status);

  return (
    <main className="mx-auto flex min-h-screen max-w-4xl flex-col gap-6 p-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">{t("deletion.admin.title")}</h1>
        <p className="text-muted-foreground">{t("deletion.admin.intro")}</p>
      </div>
      <label className="flex items-center gap-2">
        <span className="font-medium">{t("deletion.admin.filter")}</span>
        <select
          value={status ?? ""}
          onChange={(event) =>
            setStatus((event.target.value || null) as DeletionStatus | null)
          }
          className="border-input bg-background rounded-lg border px-2 py-1"
        >
          <option value="">{t("deletion.admin.all")}</option>
          {DELETION_STATUSES.map((value) => (
            <option key={value} value={value}>
              {t(`deletion.status.${value}`)}
            </option>
          ))}
        </select>
      </label>
      {requests.isPending ? (
        <p role="status">{t("common.loading")}</p>
      ) : requests.isError ? (
        <p role="alert" className="text-destructive">
          {t("deletion.errors.generic")}
        </p>
      ) : (
        <DeletionRequestsTable requests={requests.data} />
      )}
    </main>
  );
}

export default AdminDeletionRequestsPage;
