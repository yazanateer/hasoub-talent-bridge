import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDate } from "@/components/jobs/format";
import { JobFilters } from "@/components/jobs/JobFilters";
import { JobSourceBadge } from "@/components/jobs/JobSourceBadge";
import { JobStatusBadge } from "@/components/jobs/JobStatusBadge";
import { Button } from "@/components/ui/button";
import { jobErrorKey } from "@/lib/jobs/errors";
import type { AdminJobFilters, JobAdminListItem } from "@/lib/jobs/jobsApi";
import { ADMIN_JOB_NEW_PATH, adminJobPath } from "@/lib/jobs/paths";
import { useAdminJobs } from "@/lib/jobs/useAdminJobs";

function PostedBy({ job }: { job: JobAdminListItem }) {
  const { t } = useTranslation();
  if (job.source === "HL_Posted") return <JobSourceBadge source={job.source} />;
  if (job.referrer === null) {
    return (
      <span className="text-muted-foreground">
        {t("jobs.admin.referrerUnavailable")}
      </span>
    );
  }
  return (
    <span className="flex flex-col">
      <BidiText>{job.referrer.full_name ?? ""}</BidiText>
      <BidiText className="text-muted-foreground text-xs">
        {job.referrer.company_name ?? ""}
      </BidiText>
    </span>
  );
}

/** Every job in every status, with source, status, owner and expiry (14.1-14.4). */
export function AdminJobsPage() {
  const { t, i18n } = useTranslation();
  const [filters, setFilters] = useState<AdminJobFilters>({});
  const jobs = useAdminJobs(filters);
  const items = jobs.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <main className="mx-auto flex min-h-screen max-w-5xl flex-col gap-4 p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold">{t("jobs.admin.title")}</h1>
        <Link
          to={ADMIN_JOB_NEW_PATH}
          className="bg-primary text-primary-foreground rounded-lg px-3 py-1.5 text-sm font-medium"
        >
          {t("jobs.actions.create")}
        </Link>
      </div>
      <JobFilters variant="admin" value={filters} onChange={setFilters} />
      {jobs.isPending ? (
        <p role="status">{t("common.loading")}</p>
      ) : jobs.isError ? (
        <p role="alert" className="text-destructive">
          {t(jobErrorKey(jobs.error))}
        </p>
      ) : items.length === 0 ? (
        <p className="text-muted-foreground">{t("jobs.admin.empty")}</p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full text-start text-sm">
            <thead>
              <tr className="border-b">
                <th className="py-2 pe-3 text-start font-medium">
                  {t("jobs.fields.title")}
                </th>
                <th className="py-2 pe-3 text-start font-medium">
                  {t("jobs.fields.companyName")}
                </th>
                <th className="py-2 pe-3 text-start font-medium">
                  {t("jobs.fields.source")}
                </th>
                <th className="py-2 pe-3 text-start font-medium">
                  {t("jobs.fields.postedBy")}
                </th>
                <th className="py-2 pe-3 text-start font-medium">
                  {t("jobs.fields.status")}
                </th>
                <th className="py-2 pe-3 text-start font-medium">
                  {t("jobs.fields.expiryDate")}
                </th>
                <th className="py-2 text-start font-medium">
                  {t("jobs.fields.revision")}
                </th>
              </tr>
            </thead>
            <tbody>
              {items.map((job) => (
                <tr
                  key={job.id}
                  className="border-b"
                  data-testid="admin-job-row"
                >
                  <td className="py-2 pe-3">
                    <Link
                      to={adminJobPath(job.id)}
                      className="text-primary underline-offset-4 hover:underline"
                    >
                      <BidiText>{job.title}</BidiText>
                    </Link>
                  </td>
                  <td className="py-2 pe-3">
                    <BidiText>{job.company_name}</BidiText>
                  </td>
                  <td className="py-2 pe-3">
                    {t(`jobs.source.${job.source}`)}
                  </td>
                  <td className="py-2 pe-3">
                    <PostedBy job={job} />
                  </td>
                  <td className="py-2 pe-3">
                    <JobStatusBadge status={job.status} />
                  </td>
                  <td className="py-2 pe-3">
                    {formatDate(job.expiry_date, i18n.language)}
                  </td>
                  <td className="py-2">{job.revision}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {jobs.hasNextPage && (
        <Button
          variant="outline"
          disabled={jobs.isFetchingNextPage}
          onClick={() => void jobs.fetchNextPage()}
        >
          {t("jobs.actions.loadMore")}
        </Button>
      )}
    </main>
  );
}

export default AdminJobsPage;
