import { useState } from "react";
import { useTranslation } from "react-i18next";

import { DeletionRequestsTable } from "@/components/candidateFile/DeletionRequestsTable";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  FIELD_CONTROL_CLASS,
  FilterToolbar,
} from "@/components/patterns/FilterToolbar";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import {
  DELETION_STATUSES,
  type DeletionStatus,
} from "@/lib/candidateFile/candidateFileApi";
import { useDeletionRequests } from "@/lib/candidateFile/useDeletion";

const DEFAULT_STATUS: DeletionStatus = "Requested";

/** HL_Admin list of Deletion_Requests with fulfil and retry (Requirement 16.5). */
export function AdminDeletionRequestsPage() {
  const { t } = useTranslation();
  const [status, setStatus] = useState<DeletionStatus | null>(DEFAULT_STATUS);
  const requests = useDeletionRequests(status);

  return (
    <Page>
      <PageHeader
        title={t("deletion.admin.title")}
        description={t("deletion.admin.intro")}
      />
      <FilterToolbar
        label={t("deletion.admin.filter")}
        onReset={() => setStatus(DEFAULT_STATUS)}
        resetDisabled={status === DEFAULT_STATUS}
      >
        <label className="flex min-w-48 flex-col gap-1.5">
          <span className="text-sm font-medium">
            {t("deletion.admin.filter")}
          </span>
          <select
            value={status ?? ""}
            onChange={(event) =>
              setStatus((event.target.value || null) as DeletionStatus | null)
            }
            className={FIELD_CONTROL_CLASS}
          >
            <option value="">{t("deletion.admin.all")}</option>
            {DELETION_STATUSES.map((value) => (
              <option key={value} value={value}>
                {t(`deletion.status.${value}`)}
              </option>
            ))}
          </select>
        </label>
      </FilterToolbar>
      {requests.isPending ? (
        <LoadingState />
      ) : requests.isError ? (
        <ErrorState
          message={t("deletion.errors.generic")}
          onRetry={() => void requests.refetch()}
        />
      ) : (
        <div className="bg-card overflow-x-auto rounded-lg border p-4">
          <DeletionRequestsTable requests={requests.data} />
        </div>
      )}
    </Page>
  );
}

export default AdminDeletionRequestsPage;
