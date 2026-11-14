import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDate } from "@/components/jobs/format";
import { ReferralAvailableBadge } from "@/components/jobs/ReferralAvailableBadge";
import { browsingErrorKey } from "@/lib/jobs/errors";
import { CANDIDATE_JOBS_PATH } from "@/lib/jobs/paths";
import { useCandidateJob } from "@/lib/jobs/useCandidateJobs";

/**
 * One open job. Shows the "Referral available" marker and nothing about the
 * Referrer. The application link is shown as text; the Apply action that
 * records Interested belongs to applications-external-flow (A12).
 */
export function CandidateJobDetailPage() {
  const { t, i18n } = useTranslation();
  const { jobId } = useParams();
  const job = useCandidateJob(jobId);

  if (job.isPending) {
    return (
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  if (job.isError) {
    return (
      <main className="mx-auto flex max-w-3xl flex-col gap-4 p-6">
        <p role="alert" className="text-destructive">
          {t(browsingErrorKey(job.error))}
        </p>
        <Link
          to={CANDIDATE_JOBS_PATH}
          className="text-primary underline-offset-4 hover:underline"
        >
          {t("jobs.candidate.title")}
        </Link>
      </main>
    );
  }
  const current = job.data;

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-4 p-6">
      <p className="text-muted-foreground text-sm">
        {t("jobs.candidate.detailTitle")}
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-semibold">
          <BidiText>{current.title}</BidiText>
        </h1>
        {current.referral_available && <ReferralAvailableBadge />}
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
        <dt className="font-medium">{t("jobs.fields.companyName")}</dt>
        <dd>
          <BidiText>{current.company_name}</BidiText>
        </dd>
        <dt className="font-medium">{t("jobs.fields.location")}</dt>
        <dd>
          {current.location ? <BidiText>{current.location}</BidiText> : null}
          {current.is_remote && ` · ${t("jobs.fields.isRemote")}`}
        </dd>
        <dt className="font-medium">{t("jobs.fields.employmentType")}</dt>
        <dd>{t(`jobs.employmentType.${current.employment_type}`)}</dd>
        <dt className="font-medium">{t("jobs.fields.seniority")}</dt>
        <dd>{t(`jobs.seniority.${current.seniority}`)}</dd>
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
        <dt className="font-medium">{t("jobs.fields.requiredSkills")}</dt>
        <dd>
          <BidiText>{current.required_skills.join(", ")}</BidiText>
        </dd>
        <dt className="font-medium">{t("jobs.fields.nice_to_have_skills")}</dt>
        <dd>
          <BidiText>{current.nice_to_have_skills.join(", ")}</BidiText>
        </dd>
        <dt className="font-medium">{t("jobs.fields.expiryDate")}</dt>
        <dd>{formatDate(current.expiry_date, i18n.language)}</dd>
        <dt className="font-medium">{t("jobs.fields.applicationLink")}</dt>
        <dd dir="ltr" className="text-start break-all">
          {current.application_link}
        </dd>
      </dl>
      <section className="flex flex-col gap-1">
        <h2 className="font-semibold">{t("jobs.fields.description")}</h2>
        <BidiText block className="whitespace-pre-line">
          {current.description}
        </BidiText>
      </section>
    </main>
  );
}

export default CandidateJobDetailPage;
