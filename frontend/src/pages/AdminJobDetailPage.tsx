import { useState } from "react";
import { useTranslation } from "react-i18next";
import { ListOrdered, Pencil } from "lucide-react";
import { Link, useParams } from "react-router";

import { BidiText } from "@/components/BidiText";
import { ExternalLinkagePanel } from "@/components/externalJobs/ExternalLinkagePanel";
import { formatDate, formatDateTime } from "@/components/jobs/format";
import { JobSourceBadge } from "@/components/jobs/JobSourceBadge";
import { JobStatusBadge } from "@/components/jobs/JobStatusBadge";
import { JobStatusControls } from "@/components/jobs/JobStatusControls";
import { StatusHistoryTable } from "@/components/jobs/StatusHistoryTable";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { ReferrerThreadsSection } from "@/components/threads/ReferrerThreadsSection";
import { buttonVariants } from "@/components/ui/button";
import { jobErrorKey } from "@/lib/jobs/errors";
import { adminJobEditPath } from "@/lib/jobs/paths";
import { adminJobRankingPath } from "@/lib/matching/paths";
import { useAdminJob, useChangeAdminJobStatus } from "@/lib/jobs/useAdminJobs";
import {
  adminReferrerAccountPath,
  adminReferrerThreadPath,
} from "@/lib/threads/paths";

/** One job: all fields, status controls and the status history (14.5, 18.4). */
export function AdminJobDetailPage() {
  const { t, i18n } = useTranslation();
  const { jobId } = useParams();
  const job = useAdminJob(jobId);
  const changeStatus = useChangeAdminJobStatus();
  const [statusError, setStatusError] = useState<string | null>(null);

  const crumbs = useRouteBreadcrumbs();

  if (job.isPending) {
    return (
      <Page>
        <LoadingState />
      </Page>
    );
  }
  if (job.isError) {
    return (
      <Page>
        <ErrorState
          message={t(jobErrorKey(job.error))}
          onRetry={() => void job.refetch()}
        />
      </Page>
    );
  }
  const current = job.data;

  return (
    <Page width="wide">
      <PageHeader
        breadcrumbs={crumbs}
        title={<BidiText>{current.title}</BidiText>}
        documentTitle={current.title}
        meta={
          <>
            <JobStatusBadge status={current.status} />
            <JobSourceBadge source={current.source} />
          </>
        }
        actions={
          <>
            {current.status !== "Closed" && (
              <Link
                to={adminJobEditPath(current.id)}
                className={buttonVariants({ variant: "outline", size: "lg" })}
              >
                <Pencil aria-hidden="true" data-icon="inline-start" />
                {t("jobs.actions.edit")}
              </Link>
            )}
            <Link
              to={adminJobRankingPath(current.id)}
              className={buttonVariants({ variant: "brand", size: "lg" })}
            >
              <ListOrdered aria-hidden="true" data-icon="inline-start" />
              {t("jobs.actions.ranking")}
            </Link>
          </>
        }
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <aside className="bg-card flex flex-col gap-3 rounded-lg border p-4 lg:sticky lg:top-20 lg:order-last">
          <h2 className="font-semibold">{t("jobs.fields.status")}</h2>
          {statusError && (
            <p role="alert" className="text-destructive text-sm">
              {t(statusError)}
            </p>
          )}
          <JobStatusControls
            allowed={current.allowed_transitions}
            pending={changeStatus.isPending}
            onChange={(status) => {
              setStatusError(null);
              changeStatus.mutate(
                { jobId: current.id, status },
                {
                  onError: (error) => {
                    setStatusError(jobErrorKey(error));
                    void job.refetch();
                  },
                },
              );
            }}
          />
        </aside>
        <div className="flex min-w-0 flex-col gap-6">
          <Panel title={t("jobs.fields.description")}>
            <BidiText block className="max-w-prose whitespace-pre-line">
              {current.description}
            </BidiText>
          </Panel>
          <Panel title={t("jobs.admin.detailsTitle")}>
            <dl className="wide:grid-cols-[minmax(10rem,auto)_1fr] grid gap-x-6 gap-y-3 text-sm">
              <dt className="text-muted-foreground">
                {t("jobs.fields.companyName")}
              </dt>
              <dd>
                <BidiText>{current.company_name}</BidiText>
              </dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.location")}
              </dt>
              <dd>
                <BidiText>{current.location}</BidiText>
                {current.is_remote && ` · ${t("jobs.fields.isRemote")}`}
              </dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.employmentType")}
              </dt>
              <dd>{t(`jobs.employmentType.${current.employment_type}`)}</dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.seniority")}
              </dt>
              <dd>{t(`jobs.seniority.${current.seniority}`)}</dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.requiredSkills")}
              </dt>
              <dd>
                <BidiText>{current.required_skills.join(", ")}</BidiText>
              </dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.nice_to_have_skills")}
              </dt>
              <dd>
                <BidiText>{current.nice_to_have_skills.join(", ")}</BidiText>
              </dd>
              {current.salary && (
                <>
                  <dt className="text-muted-foreground">
                    {t("jobs.fields.salaryMin")}
                  </dt>
                  <dd dir="ltr" className="text-start">
                    {current.salary.currency}{" "}
                    {new Intl.NumberFormat(i18n.language).format(
                      current.salary.minimum,
                    )}
                  </dd>
                  <dt className="text-muted-foreground">
                    {t("jobs.fields.salaryMax")}
                  </dt>
                  <dd dir="ltr" className="text-start">
                    {current.salary.currency}{" "}
                    {new Intl.NumberFormat(i18n.language).format(
                      current.salary.maximum,
                    )}
                  </dd>
                </>
              )}
              <dt className="text-muted-foreground">
                {t("jobs.fields.applicationLink")}
              </dt>
              <dd dir="ltr" className="text-start break-all">
                {current.application_link}
              </dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.expiryDate")}
              </dt>
              <dd>{formatDate(current.expiry_date, i18n.language)}</dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.postedBy")}
              </dt>
              <dd dir="ltr" className="text-start font-mono text-xs">
                {current.source === "Referral" ? (
                  <Link
                    to={adminReferrerAccountPath(current.posted_by)}
                    className="text-brand underline-offset-4 hover:underline"
                  >
                    {current.posted_by}
                  </Link>
                ) : (
                  current.posted_by
                )}
              </dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.revision")}
              </dt>
              <dd>{current.revision}</dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.createdAt")}
              </dt>
              <dd>{formatDateTime(current.created_at, i18n.language)}</dd>
            </dl>
          </Panel>
          {current.external_linkage && (
            <ExternalLinkagePanel linkage={current.external_linkage} />
          )}
          <div className="bg-card wide:p-6 overflow-x-auto rounded-lg border p-4">
            <StatusHistoryTable entries={current.history} />
          </div>
          {current.source === "Referral" && (
            // HL-posted jobs have no Referrer, so no Referrer_Thread panel (22.3).
            <div className="bg-card wide:p-6 rounded-lg border p-4">
              <ReferrerThreadsSection
                title={t("threads.admin.referrerPanelTitle")}
                anchor={{ kind: "adminJob", jobId: current.id }}
                threadPath={adminReferrerThreadPath}
                canStart
              />
            </div>
          )}
        </div>
      </div>
    </Page>
  );
}

export default AdminJobDetailPage;
