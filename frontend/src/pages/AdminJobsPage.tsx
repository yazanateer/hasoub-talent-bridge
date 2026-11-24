import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Plus } from "lucide-react";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDate } from "@/components/jobs/format";
import { JobFilters } from "@/components/jobs/JobFilters";
import { JobSourceBadge } from "@/components/jobs/JobSourceBadge";
import { JobStatusBadge } from "@/components/jobs/JobStatusBadge";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { type Column, DataTable } from "@/components/patterns/DataTable";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { TableLink } from "@/components/patterns/TableLink";
import { Button, buttonVariants } from "@/components/ui/button";
import { jobErrorKey } from "@/lib/jobs/errors";
import type { AdminJobFilters, JobAdminListItem } from "@/lib/jobs/jobsApi";
import { ADMIN_JOB_NEW_PATH, adminJobPath } from "@/lib/jobs/paths";
import { useAdminJobs } from "@/lib/jobs/useAdminJobs";
import { adminJobRankingPath } from "@/lib/matching/paths";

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

  const columns: Column<JobAdminListItem>[] = [
    {
      id: "title",
      header: t("jobs.fields.title"),
      cell: (job) => (
        <TableLink to={adminJobPath(job.id)}>
          <BidiText>{job.title}</BidiText>
        </TableLink>
      ),
    },
    {
      id: "company",
      header: t("jobs.fields.companyName"),
      cell: (job) => <BidiText>{job.company_name}</BidiText>,
    },
    {
      id: "source",
      header: t("jobs.fields.source"),
      cell: (job) => t(`jobs.source.${job.source}`),
    },
    {
      id: "postedBy",
      header: t("jobs.fields.postedBy"),
      cell: (job) => <PostedBy job={job} />,
    },
    {
      id: "status",
      header: t("jobs.fields.status"),
      cell: (job) => <JobStatusBadge status={job.status} />,
    },
    {
      id: "expiry",
      header: t("jobs.fields.expiryDate"),
      cell: (job) => formatDate(job.expiry_date, i18n.language),
    },
    {
      id: "revision",
      header: t("jobs.fields.revision"),
      cell: (job) => job.revision,
    },
    {
      id: "ranking",
      header: t("jobs.admin.rankingColumn"),
      cell: (job) => (
        <Link
          to={adminJobRankingPath(job.id)}
          className="text-brand font-medium underline-offset-4 hover:underline"
        >
          {t("jobs.actions.ranking")}
        </Link>
      ),
    },
  ];

  return (
    <Page width="wide">
      <PageHeader
        title={t("jobs.admin.title")}
        description={t("jobs.admin.description")}
        actions={
          <Link
            to={ADMIN_JOB_NEW_PATH}
            className={buttonVariants({ variant: "brand", size: "lg" })}
          >
            <Plus aria-hidden="true" data-icon="inline-start" />
            {t("jobs.actions.create")}
          </Link>
        }
      />
      <JobFilters variant="admin" value={filters} onChange={setFilters} />
      {jobs.isPending ? (
        <LoadingState />
      ) : jobs.isError ? (
        <ErrorState
          message={t(jobErrorKey(jobs.error))}
          onRetry={() => void jobs.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState title={t("jobs.admin.empty")} />
      ) : (
        <DataTable
          caption={t("jobs.admin.caption")}
          columns={columns}
          rows={items}
          rowKey={(job) => job.id}
          rowTestId="admin-job-row"
        />
      )}
      {jobs.hasNextPage && (
        <Button
          variant="outline"
          className="self-start"
          disabled={jobs.isFetchingNextPage}
          onClick={() => void jobs.fetchNextPage()}
        >
          {t("jobs.actions.loadMore")}
        </Button>
      )}
    </Page>
  );
}

export default AdminJobsPage;
