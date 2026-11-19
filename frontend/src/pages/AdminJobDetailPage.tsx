import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDate, formatDateTime } from "@/components/jobs/format";
import { JobSourceBadge } from "@/components/jobs/JobSourceBadge";
import { JobStatusBadge } from "@/components/jobs/JobStatusBadge";
import { JobStatusControls } from "@/components/jobs/JobStatusControls";
import { StatusHistoryTable } from "@/components/jobs/StatusHistoryTable";
import { ReferrerThreadsSection } from "@/components/threads/ReferrerThreadsSection";
import { jobErrorKey } from "@/lib/jobs/errors";
import { adminJobEditPath } from "@/lib/jobs/paths";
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

  if (job.isPending) {
    return (
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  if (job.isError) {
    return (
      <p role="alert" className="text-destructive p-6">
        {t(jobErrorKey(job.error))}
      </p>
    );
  }
  const current = job.data;

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-4 p-6">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-semibold">
          <BidiText>{current.title}</BidiText>
        </h1>
        <JobStatusBadge status={current.status} />
        <JobSourceBadge source={current.source} />
      </div>
      {current.status !== "Closed" && (
        <Link
          to={adminJobEditPath(current.id)}
          className="text-primary w-fit underline-offset-4 hover:underline"
        >
          {t("jobs.actions.edit")}
        </Link>
      )}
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
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
        <dt className="font-medium">{t("jobs.fields.companyName")}</dt>
        <dd>
          <BidiText>{current.company_name}</BidiText>
        </dd>
        <dt className="font-medium">{t("jobs.fields.location")}</dt>
        <dd>
          <BidiText>{current.location}</BidiText>
          {current.is_remote && ` · ${t("jobs.fields.isRemote")}`}
        </dd>
        <dt className="font-medium">{t("jobs.fields.employmentType")}</dt>
        <dd>{t(`jobs.employmentType.${current.employment_type}`)}</dd>
        <dt className="font-medium">{t("jobs.fields.seniority")}</dt>
        <dd>{t(`jobs.seniority.${current.seniority}`)}</dd>
        <dt className="font-medium">{t("jobs.fields.requiredSkills")}</dt>
        <dd>
          <BidiText>{current.required_skills.join(", ")}</BidiText>
        </dd>
        <dt className="font-medium">{t("jobs.fields.nice_to_have_skills")}</dt>
        <dd>
          <BidiText>{current.nice_to_have_skills.join(", ")}</BidiText>
        </dd>
        {current.salary && (
          <>
            <dt className="font-medium">{t("jobs.fields.salaryMin")}</dt>
            <dd dir="ltr" className="text-start">
              {current.salary.currency}{" "}
              {new Intl.NumberFormat(i18n.language).format(
                current.salary.minimum,
              )}
            </dd>
            <dt className="font-medium">{t("jobs.fields.salaryMax")}</dt>
            <dd dir="ltr" className="text-start">
              {current.salary.currency}{" "}
              {new Intl.NumberFormat(i18n.language).format(
                current.salary.maximum,
              )}
            </dd>
          </>
        )}
        <dt className="font-medium">{t("jobs.fields.applicationLink")}</dt>
        <dd dir="ltr" className="text-start break-all">
          {current.application_link}
        </dd>
        <dt className="font-medium">{t("jobs.fields.expiryDate")}</dt>
        <dd>{formatDate(current.expiry_date, i18n.language)}</dd>
        <dt className="font-medium">{t("jobs.fields.postedBy")}</dt>
        <dd dir="ltr" className="text-start font-mono text-xs">
          {current.source === "Referral" ? (
            <Link
              to={adminReferrerAccountPath(current.posted_by)}
              className="text-primary underline-offset-4 hover:underline"
            >
              {current.posted_by}
            </Link>
          ) : (
            current.posted_by
          )}
        </dd>
        <dt className="font-medium">{t("jobs.fields.revision")}</dt>
        <dd>{current.revision}</dd>
        <dt className="font-medium">{t("jobs.fields.createdAt")}</dt>
        <dd>{formatDateTime(current.created_at, i18n.language)}</dd>
      </dl>
      <section className="flex flex-col gap-1">
        <h2 className="font-semibold">{t("jobs.fields.description")}</h2>
        <BidiText block className="whitespace-pre-line">
          {current.description}
        </BidiText>
      </section>
      <StatusHistoryTable entries={current.history} />
      {current.source === "Referral" && (
        // HL-posted jobs have no Referrer, so no Referrer_Thread panel (22.3).
        <ReferrerThreadsSection
          title={t("threads.admin.referrerPanelTitle")}
          anchor={{ kind: "adminJob", jobId: current.id }}
          threadPath={adminReferrerThreadPath}
          canStart
        />
      )}
    </main>
  );
}

export default AdminJobDetailPage;
