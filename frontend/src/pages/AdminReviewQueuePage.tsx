import { useTranslation } from "react-i18next";

import { BidiText } from "@/components/BidiText";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { type Column, DataTable } from "@/components/patterns/DataTable";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { StatusBadge } from "@/components/patterns/StatusBadge";
import { TableLink } from "@/components/patterns/TableLink";
import type { CandidateRecordAdmin } from "@/lib/candidates/adminApi";
import { adminCandidatePath } from "@/lib/candidates/paths";
import { useReviewQueue } from "@/lib/candidates/useAdminReview";

/** Under_Review records (List pattern); request unchanged (6.10, 11.7). */
export function AdminReviewQueuePage() {
  const { t } = useTranslation();
  const queue = useReviewQueue();

  const columns: Column<CandidateRecordAdmin>[] = [
    {
      id: "name",
      header: t("candidate.fields.full_name"),
      cell: (record) => (
        <TableLink to={adminCandidatePath(record.id)}>
          <BidiText>{record.full_name}</BidiText>
        </TableLink>
      ),
    },
    {
      id: "status",
      header: t("registrations.columns.status"),
      cell: (record) => (
        <StatusBadge kind="lifecycle" value={record.lifecycle_state} />
      ),
    },
    {
      id: "location",
      header: t("candidate.fields.location"),
      cell: (record) => <BidiText>{record.location}</BidiText>,
    },
    {
      id: "years",
      header: t("candidate.fields.years_experience"),
      cell: (record) => record.years_experience,
    },
  ];

  return (
    <Page>
      <PageHeader
        title={t("review.queue.title")}
        description={t("review.queue.description")}
      />
      {queue.isPending ? (
        <LoadingState />
      ) : queue.isError ? (
        <ErrorState
          message={t("review.errors.generic")}
          onRetry={() => void queue.refetch()}
        />
      ) : queue.data.length === 0 ? (
        <EmptyState title={t("review.queue.empty")} />
      ) : (
        <DataTable
          caption={t("review.queue.caption")}
          columns={columns}
          rows={queue.data}
          rowKey={(record) => record.id}
        />
      )}
    </Page>
  );
}

export default AdminReviewQueuePage;
