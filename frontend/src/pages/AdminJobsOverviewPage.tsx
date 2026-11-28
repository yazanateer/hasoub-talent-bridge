import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { DataTable } from "@/components/patterns/DataTable";
import {
  FIELD_CONTROL_CLASS,
  FilterToolbar,
} from "@/components/patterns/FilterToolbar";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { StatusBadge } from "@/components/patterns/StatusBadge";
import { TableLink } from "@/components/patterns/TableLink";
import { formatDate } from "@/components/jobs/format";
import type { JobsSort } from "@/lib/dashboard/types";
import { useJobsOverview } from "@/lib/dashboard/useDashboard";
import {
  JOB_SOURCES,
  JOB_STATUSES,
  type JobSource,
  type JobStatus,
} from "@/lib/jobs/jobsApi";
import { adminJobRankingPath } from "@/lib/matching/paths";

const SORTS: readonly JobsSort[] = ["expiry", "interested", "submitted"];
const selectClass = `${FIELD_CONTROL_CLASS} min-w-40 text-start`;

/**
 * Jobs_View (admin-dashboard-and-analytics 5): every job with source, status,
 * expiry and the interested and submitted counts; each row links to the job's
 * ranking (5.5). Count sorts are off while counts are unavailable.
 */
export function AdminJobsOverviewPage() {
  const { t, i18n } = useTranslation();
  const [source, setSource] = useState<JobSource | "">("");
  const [status, setStatus] = useState<JobStatus | "">("");
  const [sort, setSort] = useState<JobsSort>("expiry");
  const overview = useJobsOverview({
    sort,
    ...(source ? { source } : {}),
    ...(status ? { status } : {}),
  });
  const countsAvailable = overview.data?.counts_available ?? true;
  const count = (value: number | null) =>
    value === null ? t("dashboard.jobs.countUnavailable") : String(value);

  return (
    <Page width="wide">
      <PageHeader
        title={t("dashboard.jobs.title")}
        description={t("dashboard.jobs.intro")}
      />
      <FilterToolbar
        label={t("dashboard.jobs.filters")}
        onReset={() => {
          setSource("");
          setStatus("");
          setSort("expiry");
        }}
        resetDisabled={!source && !status && sort === "expiry"}
      >
        <fieldset className="flex flex-wrap items-end gap-3">
          <legend className="sr-only">{t("dashboard.jobs.filters")}</legend>
          <div className="flex min-w-0 flex-col gap-1">
            <label htmlFor="jobs-source" className="text-sm font-medium">
              {t("jobs.fields.source")}
            </label>
            <select
              id="jobs-source"
              className={selectClass}
              value={source}
              onChange={(event) =>
                setSource(event.target.value as JobSource | "")
              }
            >
              <option value="">{t("jobs.filters.any")}</option>
              {JOB_SOURCES.map((value) => (
                <option key={value} value={value}>
                  {t(`jobs.source.${value}`)}
                </option>
              ))}
            </select>
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <label htmlFor="jobs-status" className="text-sm font-medium">
              {t("jobs.fields.status")}
            </label>
            <select
              id="jobs-status"
              className={selectClass}
              value={status}
              onChange={(event) =>
                setStatus(event.target.value as JobStatus | "")
              }
            >
              <option value="">{t("jobs.filters.any")}</option>
              {JOB_STATUSES.map((value) => (
                <option key={value} value={value}>
                  {t(`jobs.status.${value}`)}
                </option>
              ))}
            </select>
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <label htmlFor="jobs-sort" className="text-sm font-medium">
              {t("dashboard.jobs.sort")}
            </label>
            <select
              id="jobs-sort"
              className={selectClass}
              value={sort}
              onChange={(event) => setSort(event.target.value as JobsSort)}
            >
              {SORTS.map((value) => (
                <option
                  key={value}
                  value={value}
                  disabled={value !== "expiry" && !countsAvailable}
                >
                  {t(`dashboard.jobs.sorts.${value}`)}
                </option>
              ))}
            </select>
          </div>
        </fieldset>
      </FilterToolbar>
      {!countsAvailable && (
        <p
          className="text-muted-foreground text-sm"
          data-testid="counts-unavailable"
        >
          {t("dashboard.jobs.countsUnavailable")}
        </p>
      )}
      {overview.isPending ? (
        <LoadingState />
      ) : overview.isError ? (
        <ErrorState
          message={t("dashboard.unavailable")}
          onRetry={() => void overview.refetch()}
        />
      ) : overview.data.rows.length === 0 ? (
        <EmptyState title={t("dashboard.jobs.empty")} />
      ) : (
        <DataTable
          caption={t("dashboard.jobs.title")}
          rows={overview.data.rows}
          rowKey={(row) => row.job_id}
          testId="jobs-overview"
          rowTestId="jobs-overview-row"
          columns={[
            {
              id: "title",
              header: t("jobs.fields.title"),
              cell: (row) => (
                <TableLink to={adminJobRankingPath(row.job_id)}>
                  <span dir="auto">{row.title}</span>
                </TableLink>
              ),
            },
            {
              id: "company",
              header: t("jobs.fields.companyName"),
              cell: (row) => <span dir="auto">{row.company_name}</span>,
            },
            {
              id: "source",
              header: t("jobs.fields.source"),
              cell: (row) =>
                row.posted_by_name
                  ? `${t(`jobs.source.${row.source}`)} · ${row.posted_by_name}`
                  : t(`jobs.source.${row.source}`),
            },
            {
              id: "status",
              header: t("jobs.fields.status"),
              cell: (row) => (
                <span className="flex flex-wrap items-center gap-1">
                  <StatusBadge kind="job" value={row.status} />
                  {row.expired && (
                    <span
                      data-testid="expired-mark"
                      className="text-destructive text-xs font-medium"
                    >
                      {t("dashboard.jobs.expired")}
                    </span>
                  )}
                </span>
              ),
            },
            {
              id: "expiry",
              header: t("jobs.fields.expiryDate"),
              cell: (row) => formatDate(row.expiry_date, i18n.language),
            },
            {
              id: "interested",
              header: t("dashboard.jobs.interested"),
              cell: (row) => count(row.interested),
            },
            {
              id: "submitted",
              header: t("dashboard.jobs.submitted"),
              cell: (row) => count(row.submitted),
            },
          ]}
        />
      )}
    </Page>
  );
}

export default AdminJobsOverviewPage;
