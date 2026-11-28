import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDate } from "@/components/jobs/format";
import { ReferralAvailableBadge } from "@/components/jobs/ReferralAvailableBadge";
import { publicJobPath } from "@/lib/jobs/paths";
import type { PublicJobCard as PublicJobCardData } from "@/lib/jobs/publicJobsApi";

/**
 * One card on the Public_Job_Board (public-job-board 1.2, 1.3): title,
 * company, location or remote, seniority and closing date. Job text is shown
 * as written (6.2). Nothing about the poster or the company's link.
 */
export function PublicJobCard({ job }: { job: PublicJobCardData }) {
  const { t, i18n } = useTranslation();
  return (
    <article
      className="bg-card flex h-full flex-col gap-1 rounded-lg border p-3"
      data-testid="public-job-card"
    >
      <Link
        to={publicJobPath(job.id)}
        className="line-clamp-2 text-sm font-semibold break-words underline-offset-4 hover:underline"
      >
        <BidiText>{job.title}</BidiText>
      </Link>
      <p className="text-muted-foreground flex flex-wrap gap-x-2 text-xs">
        <BidiText>{job.company_name}</BidiText>
        {job.location ? <BidiText>{job.location}</BidiText> : null}
        {job.is_remote ? <span>{t("jobs.fields.isRemote")}</span> : null}
        <span>{t(`jobs.seniority.${job.seniority}`)}</span>
      </p>
      <div className="mt-auto flex flex-wrap items-center justify-between gap-2 pt-1">
        <p className="text-muted-foreground text-xs">
          {t("publicJobs.closes", {
            date: formatDate(job.expiry_date, i18n.language),
          })}
        </p>
        {job.referral_available && <ReferralAvailableBadge />}
      </div>
    </article>
  );
}
