import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import {
  CandidateCell,
  JobCell,
} from "@/components/applications/AdminApplicationCells";
import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";
import { OverrideControl } from "@/components/applications/OverrideControl";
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
import { Button } from "@/components/ui/button";
import { applicationErrorKey } from "@/lib/applications/errors";
import { adminApplicationPath } from "@/lib/applications/paths";
import {
  APPLICATION_STATUSES,
  type AdminApplicationFilters,
  type ApplicationStatus,
} from "@/lib/applications/schemas";
import { useAdminApplications } from "@/lib/applications/useAdminApplications";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/**
 * Every application in every status, Stale included, with filters for status,
 * job and the needs-attention flag, and the Override action behind a
 * confirmation step. No score or band is shown.
 */
export function AdminApplicationsPage() {
  const { t, i18n } = useTranslation();
  const [status, setStatus] = useState<ApplicationStatus | "">("");
  const [jobId, setJobId] = useState("");
  const [needsAttention, setNeedsAttention] = useState(false);

  const trimmedJobId = jobId.trim();
  const filters: AdminApplicationFilters = {
    ...(status ? { status } : {}),
    // Only a complete id is sent, so typing does not produce validation errors.
    ...(UUID.test(trimmedJobId) ? { job_id: trimmedJobId } : {}),
    ...(needsAttention ? { needs_attention: true } : {}),
  };
  const applications = useAdminApplications(filters);
  const pages = applications.data?.pages ?? [];
  const items = pages.flatMap((page) => page.items);

  const reset = () => {
    setStatus("");
    setJobId("");
    setNeedsAttention(false);
  };

  const columns: Column<(typeof items)[number]>[] = [
    {
      id: "candidate",
      header: t("applications.list.candidate"),
      cell: (item) => <CandidateCell item={item} />,
    },
    {
      id: "job",
      header: t("applications.list.job"),
      cell: (item) => <JobCell item={item} />,
    },
    {
      id: "status",
      header: t("applications.list.status"),
      cell: (item) => (
        <span className="flex flex-col items-start gap-1">
          <ApplicationStatusBadge status={item.status} />
          {item.needs_attention && (
            <span
              data-testid="needs-attention"
              className="border-destructive/40 text-destructive rounded-full border px-2 py-0.5 text-xs font-medium"
            >
              {t("applications.admin.needsAttention")}
            </span>
          )}
        </span>
      ),
    },
    {
      id: "changed",
      header: t("applications.list.lastChange"),
      cell: (item) => formatDateTime(item.status_changed_at, i18n.language),
    },
    {
      id: "actions",
      header: t("applications.list.actions"),
      cell: (item) => (
        <span className="flex flex-col items-start gap-2">
          <Link
            to={adminApplicationPath(item.id)}
            className="text-brand font-medium underline-offset-4 hover:underline"
          >
            {t("applications.admin.open")}
          </Link>
          <OverrideControl
            applicationId={item.id}
            currentStatus={item.status}
          />
        </span>
      ),
    },
  ];

  return (
    <Page width="wide">
      <PageHeader title={t("applications.admin.title")} />
      <FilterToolbar
        label={t("applications.filters.label")}
        onReset={reset}
        resetDisabled={!status && !jobId && !needsAttention}
      >
        <fieldset className="flex min-w-0 flex-wrap items-end gap-4">
          <legend className="sr-only">{t("applications.filters.label")}</legend>
          <label className="flex flex-col gap-1.5 text-sm font-medium">
            {t("applications.filters.status")}
            <select
              value={status}
              onChange={(event) =>
                setStatus(event.target.value as ApplicationStatus | "")
              }
              className={`${FIELD_CONTROL_CLASS} min-w-44 font-normal`}
            >
              <option value="">{t("applications.filters.allStatuses")}</option>
              {APPLICATION_STATUSES.map((value) => (
                <option key={value} value={value}>
                  {t(`applications.status.${value}`)}
                </option>
              ))}
            </select>
          </label>
          <label className="flex max-w-full flex-col gap-1.5 text-sm font-medium">
            {t("applications.filters.job")}
            <input
              dir="ltr"
              value={jobId}
              onChange={(event) => setJobId(event.target.value)}
              className={`${FIELD_CONTROL_CLASS} w-80 max-w-full font-mono text-xs font-normal`}
            />
          </label>
          <label className="flex h-9 items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={needsAttention}
              onChange={(event) => setNeedsAttention(event.target.checked)}
            />
            {t("applications.filters.needsAttention")}
          </label>
        </fieldset>
      </FilterToolbar>
      {applications.isPending ? (
        <LoadingState />
      ) : applications.isError ? (
        <ErrorState
          message={t(applicationErrorKey(applications.error))}
          onRetry={() => void applications.refetch()}
        />
      ) : (
        <>
          <p
            data-testid="active-count"
            className="text-muted-foreground text-sm"
          >
            {t("applications.admin.activeCount", {
              total: pages[0]?.active_count ?? 0,
            })}
          </p>
          {items.length === 0 ? (
            <EmptyState title={t("applications.admin.empty")} />
          ) : (
            <DataTable
              caption={t("applications.admin.title")}
              columns={columns}
              rows={items}
              rowKey={(item) => item.id}
              rowTestId="admin-application-row"
            />
          )}
        </>
      )}
      {applications.hasNextPage && (
        <Button
          variant="outline"
          className="self-start"
          disabled={applications.isFetchingNextPage}
          onClick={() => void applications.fetchNextPage()}
        >
          {t("jobs.actions.loadMore")}
        </Button>
      )}
    </Page>
  );
}

export default AdminApplicationsPage;
