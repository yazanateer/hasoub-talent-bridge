import { ChevronLeft, ChevronRight } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { BidiText } from "@/components/BidiText";
import { formatDateTime } from "@/components/jobs/format";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { type Column, DataTable } from "@/components/patterns/DataTable";
import {
  FIELD_CONTROL_CLASS,
  FilterToolbar,
} from "@/components/patterns/FilterToolbar";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { TableLink } from "@/components/patterns/TableLink";
import { DetailsUnavailable } from "@/components/referrals/DetailsUnavailable";
import { ReferralStatusBadge } from "@/components/referrals/ReferralStatusBadge";
import { Button } from "@/components/ui/button";
import { adminReferralPath } from "@/lib/referrals/paths";
import {
  REFERRAL_STATUSES,
  type ReferralAdminFilters,
  type ReferralAdminItem,
  type ReferralStatus,
} from "@/lib/referrals/schemas";
import { useAdminReferralRequests } from "@/lib/referrals/useAdminReferralRequests";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

interface FilterState {
  status: ReferralStatus | "";
  jobId: string;
  candidateId: string;
  createdFrom: string;
  createdTo: string;
}

const NO_FILTERS: FilterState = {
  status: "",
  jobId: "",
  candidateId: "",
  createdFrom: "",
  createdTo: "",
};

/** The server filters; only complete ids are sent, so typing never errors. */
function toQuery(state: FilterState): ReferralAdminFilters {
  const jobId = state.jobId.trim();
  const candidateId = state.candidateId.trim();
  return {
    ...(state.status ? { status: state.status } : {}),
    ...(UUID.test(jobId) ? { job_id: jobId } : {}),
    ...(UUID.test(candidateId) ? { candidate_account_id: candidateId } : {}),
    // A day picked in the browser, inclusive at both ends, in the viewer's zone.
    ...(state.createdFrom
      ? {
          created_from: new Date(`${state.createdFrom}T00:00:00`).toISOString(),
        }
      : {}),
    ...(state.createdTo
      ? {
          created_to: new Date(`${state.createdTo}T23:59:59.999`).toISOString(),
        }
      : {}),
  };
}

/**
 * HL's referral queue: pages of 20 with previous and next, the filters of
 * requirement 6.1, the count in ``Requested`` and the total matching (12.7).
 */
export function AdminReferralRequestsPage() {
  const { t, i18n } = useTranslation();
  const [filters, setFilters] = useState<FilterState>(NO_FILTERS);
  // Cursors of the pages before the current one; the last is the current page's.
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const cursor = cursors[cursors.length - 1] ?? null;
  const query = toQuery(filters);
  const requests = useAdminReferralRequests(query, cursor);
  const page = requests.data;
  const filtered = Object.keys(query).length > 0;

  const update = (patch: Partial<FilterState>) => {
    setFilters((current) => ({ ...current, ...patch }));
    setCursors([null]);
  };
  const reset = () => update(NO_FILTERS);

  const columns: Column<ReferralAdminItem>[] = [
    {
      id: "candidate",
      header: t("referrals.list.candidate"),
      cell: (item) => (
        <TableLink to={adminReferralPath(item.id)}>
          {item.candidate_details_available && item.candidate_full_name ? (
            <BidiText>{item.candidate_full_name}</BidiText>
          ) : (
            <DetailsUnavailable />
          )}
        </TableLink>
      ),
    },
    {
      id: "job",
      header: t("referrals.list.job"),
      cell: (item) =>
        item.job_details_available && item.job_title ? (
          <span className="flex flex-col">
            <BidiText>{item.job_title}</BidiText>
            {item.job_company_name && (
              <BidiText className="text-muted-foreground text-xs">
                {item.job_company_name}
              </BidiText>
            )}
          </span>
        ) : (
          <DetailsUnavailable />
        ),
    },
    {
      id: "status",
      header: t("referrals.list.status"),
      cell: (item) => <ReferralStatusBadge status={item.status} />,
    },
    {
      id: "created",
      header: t("referrals.list.created"),
      cell: (item) => formatDateTime(item.created_at, i18n.language),
    },
    {
      id: "changed",
      header: t("referrals.list.lastChange"),
      cell: (item) => formatDateTime(item.status_changed_at, i18n.language),
    },
  ];

  return (
    <Page width="wide">
      <PageHeader title={t("referrals.admin.title")} />
      <FilterToolbar
        label={t("referrals.filters.label")}
        onReset={reset}
        resetDisabled={!filtered && !filters.jobId && !filters.candidateId}
      >
        <fieldset className="flex min-w-0 flex-wrap items-end gap-4">
          <legend className="sr-only">{t("referrals.filters.label")}</legend>
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            {t("referrals.filters.status")}
            <select
              data-testid="filter-status"
              value={filters.status}
              onChange={(event) =>
                update({ status: event.target.value as ReferralStatus | "" })
              }
              className={`${FIELD_CONTROL_CLASS} min-w-44 font-normal`}
            >
              <option value="">{t("referrals.filters.allStatuses")}</option>
              {REFERRAL_STATUSES.map((value) => (
                <option key={value} value={value}>
                  {t(`referrals.status.${value}`)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex max-w-full flex-col gap-1.5 text-sm font-medium">
            {t("referrals.filters.job")}
            <input
              dir="ltr"
              data-testid="filter-job"
              value={filters.jobId}
              onChange={(event) => update({ jobId: event.target.value })}
              className={`${FIELD_CONTROL_CLASS} w-80 max-w-full font-mono text-xs font-normal`}
            />
          </label>
          <label className="flex max-w-full flex-col gap-1.5 text-sm font-medium">
            {t("referrals.filters.candidate")}
            <input
              dir="ltr"
              data-testid="filter-candidate"
              value={filters.candidateId}
              onChange={(event) => update({ candidateId: event.target.value })}
              className={`${FIELD_CONTROL_CLASS} w-80 max-w-full font-mono text-xs font-normal`}
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            {t("referrals.filters.createdFrom")}
            <input
              type="date"
              data-testid="filter-from"
              value={filters.createdFrom}
              max={filters.createdTo || undefined}
              onChange={(event) => update({ createdFrom: event.target.value })}
              className={`${FIELD_CONTROL_CLASS} font-normal`}
            />
          </label>
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            {t("referrals.filters.createdTo")}
            <input
              type="date"
              data-testid="filter-to"
              value={filters.createdTo}
              min={filters.createdFrom || undefined}
              onChange={(event) => update({ createdTo: event.target.value })}
              className={`${FIELD_CONTROL_CLASS} font-normal`}
            />
          </label>
        </fieldset>
      </FilterToolbar>
      {requests.isPending ? (
        <LoadingState />
      ) : requests.isError ? (
        <ErrorState
          message={t("referrals.loadError")}
          onRetry={() => void requests.refetch()}
        />
      ) : (
        <>
          <p className="text-muted-foreground flex flex-wrap gap-x-4 text-sm">
            <span data-testid="requested-count">
              {t("referrals.admin.requestedCount", {
                count: page?.requested_count ?? 0,
              })}
            </span>
            <span data-testid="total-count">
              {t("referrals.admin.totalCount", {
                count: page?.total_count ?? 0,
              })}
            </span>
          </p>
          {!page || page.items.length === 0 ? (
            <EmptyState
              title={
                filtered
                  ? t("referrals.empty.adminFiltered")
                  : t("referrals.empty.admin")
              }
              action={
                filtered ? (
                  <Button variant="outline" onClick={reset}>
                    {t("referrals.empty.clearFilters")}
                  </Button>
                ) : undefined
              }
            />
          ) : (
            <DataTable
              caption={t("referrals.admin.title")}
              columns={columns}
              rows={page.items}
              rowKey={(item) => item.id}
              rowTestId="admin-referral-row"
            />
          )}
          {(cursors.length > 1 || page?.next_cursor) && (
            <nav
              aria-label={t("referrals.admin.title")}
              className="flex flex-wrap items-center gap-3"
            >
              <Button
                variant="outline"
                data-testid="page-previous"
                disabled={cursors.length <= 1 || requests.isFetching}
                onClick={() => setCursors((list) => list.slice(0, -1))}
              >
                <ChevronLeft
                  aria-hidden="true"
                  data-icon="inline-start"
                  className="rtl:-scale-x-100"
                />
                {t("referrals.admin.previous")}
              </Button>
              <span className="text-muted-foreground text-sm">
                {t("referrals.admin.page", { page: cursors.length })}
              </span>
              <Button
                variant="outline"
                data-testid="page-next"
                disabled={!page?.next_cursor || requests.isFetching}
                onClick={() =>
                  page?.next_cursor &&
                  setCursors((list) => [...list, page.next_cursor])
                }
              >
                {t("referrals.admin.next")}
                <ChevronRight
                  aria-hidden="true"
                  data-icon="inline-end"
                  className="rtl:-scale-x-100"
                />
              </Button>
            </nav>
          )}
        </>
      )}
    </Page>
  );
}

export default AdminReferralRequestsPage;
