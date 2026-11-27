import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDate, formatSalary } from "@/components/jobs/format";
import { JobSourceBadge } from "@/components/jobs/JobSourceBadge";
import { JobStatusBadge } from "@/components/jobs/JobStatusBadge";
import { ReferralAvailableBadge } from "@/components/jobs/ReferralAvailableBadge";
import type {
  EmploymentType,
  JobSource,
  JobStatus,
  SalaryRange,
  Seniority,
} from "@/lib/jobs/jobsApi";

export interface JobCardJob {
  id: string;
  title: string;
  company_name: string;
  location?: string;
  is_remote?: boolean;
  employment_type?: EmploymentType;
  seniority?: Seniority;
  salary?: SalaryRange | null;
  source: JobSource;
  status?: JobStatus;
  expiry_date: string;
  referral_available?: boolean;
}

interface JobCardProps {
  job: JobCardJob;
  /** Where the title links to, if anywhere. */
  to?: string;
  children?: ReactNode;
}

/** A job summary. Job text goes through BidiText; nothing about candidates. */
export function JobCard({ job, to, children }: JobCardProps) {
  const { t, i18n } = useTranslation();
  const title = <BidiText className="font-semibold">{job.title}</BidiText>;
  return (
    <article
      className="flex flex-col gap-2 rounded-lg border p-4"
      data-testid="job-card"
    >
      <div data-actions className="flex flex-wrap items-center gap-2">
        {to ? (
          <Link to={to} className="underline-offset-4 hover:underline">
            {title}
          </Link>
        ) : (
          title
        )}
        {job.status && <JobStatusBadge status={job.status} />}
        {job.referral_available ? (
          <ReferralAvailableBadge />
        ) : (
          job.referral_available === undefined && (
            <JobSourceBadge source={job.source} />
          )
        )}
      </div>
      <p className="text-muted-foreground flex flex-wrap gap-x-3 gap-y-1 text-sm">
        <BidiText>{job.company_name}</BidiText>
        {job.location ? <BidiText>{job.location}</BidiText> : null}
        {job.is_remote ? <span>{t("jobs.fields.isRemote")}</span> : null}
        {job.employment_type ? (
          <span>{t(`jobs.employmentType.${job.employment_type}`)}</span>
        ) : null}
        {job.seniority ? (
          <span>{t(`jobs.seniority.${job.seniority}`)}</span>
        ) : null}
        {job.salary ? (
          <span dir="ltr">{formatSalary(job.salary, i18n.language)}</span>
        ) : null}
        <span>
          {t("jobs.fields.expiryDate")}:{" "}
          {formatDate(job.expiry_date, i18n.language)}
        </span>
      </p>
      {children}
    </article>
  );
}
