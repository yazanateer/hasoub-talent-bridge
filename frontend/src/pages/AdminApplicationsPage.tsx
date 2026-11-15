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

  return (
    <main className="mx-auto flex min-h-screen max-w-6xl flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold">
        {t("applications.admin.title")}
      </h1>
      <fieldset className="flex flex-wrap items-end gap-4 rounded-lg border p-3">
        <legend className="px-1 text-sm font-medium">
          {t("applications.filters.label")}
        </legend>
        <label className="flex flex-col gap-1 text-sm">
          {t("applications.filters.status")}
          <select
            value={status}
            onChange={(event) =>
              setStatus(event.target.value as ApplicationStatus | "")
            }
            className="bg-background h-8 rounded-lg border px-2"
          >
            <option value="">{t("applications.filters.allStatuses")}</option>
            {APPLICATION_STATUSES.map((value) => (
              <option key={value} value={value}>
                {t(`applications.status.${value}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1 text-sm">
          {t("applications.filters.job")}
          <input
            dir="ltr"
            value={jobId}
            onChange={(event) => setJobId(event.target.value)}
            className="bg-background h-8 w-80 max-w-full rounded-lg border px-2 font-mono text-xs"
          />
        </label>
        <label className="flex h-8 items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={needsAttention}
            onChange={(event) => setNeedsAttention(event.target.checked)}
          />
          {t("applications.filters.needsAttention")}
        </label>
      </fieldset>
      {applications.isPending ? (
        <p role="status">{t("common.loading")}</p>
      ) : applications.isError ? (
        <p role="alert" className="text-destructive">
          {t(applicationErrorKey(applications.error))}
        </p>
      ) : (
        <>
          <p data-testid="active-count" className="text-sm">
            {t("applications.admin.activeCount", {
              total: pages[0]?.active_count ?? 0,
            })}
          </p>
          {items.length === 0 ? (
            <p className="text-muted-foreground">
              {t("applications.admin.empty")}
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-start text-sm">
                <thead>
                  <tr className="border-b">
                    <th className="py-2 pe-3 text-start font-medium">
                      {t("applications.list.candidate")}
                    </th>
                    <th className="py-2 pe-3 text-start font-medium">
                      {t("applications.list.job")}
                    </th>
                    <th className="py-2 pe-3 text-start font-medium">
                      {t("applications.list.status")}
                    </th>
                    <th className="py-2 pe-3 text-start font-medium">
                      {t("applications.list.lastChange")}
                    </th>
                    <th className="py-2 text-start font-medium">
                      {t("applications.list.actions")}
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((item) => (
                    <tr
                      key={item.id}
                      className="border-b align-top"
                      data-testid="admin-application-row"
                    >
                      <td className="py-2 pe-3">
                        <CandidateCell item={item} />
                      </td>
                      <td className="py-2 pe-3">
                        <JobCell item={item} />
                      </td>
                      <td className="py-2 pe-3">
                        <span className="flex flex-col items-start gap-1">
                          <ApplicationStatusBadge status={item.status} />
                          {item.needs_attention && (
                            <span
                              data-testid="needs-attention"
                              className="rounded-md border px-1.5 py-0.5 text-xs font-medium"
                            >
                              {t("applications.admin.needsAttention")}
                            </span>
                          )}
                        </span>
                      </td>
                      <td className="py-2 pe-3">
                        {formatDateTime(item.status_changed_at, i18n.language)}
                      </td>
                      <td className="py-2">
                        <span className="flex flex-col items-start gap-2">
                          <Link
                            to={adminApplicationPath(item.id)}
                            className="text-primary underline-offset-4 hover:underline"
                          >
                            {t("applications.admin.open")}
                          </Link>
                          <OverrideControl
                            applicationId={item.id}
                            currentStatus={item.status}
                          />
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
      {applications.hasNextPage && (
        <Button
          variant="outline"
          disabled={applications.isFetchingNextPage}
          onClick={() => void applications.fetchNextPage()}
        >
          {t("jobs.actions.loadMore")}
        </Button>
      )}
    </main>
  );
}

export default AdminApplicationsPage;
