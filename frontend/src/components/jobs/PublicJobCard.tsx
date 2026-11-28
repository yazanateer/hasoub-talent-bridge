import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDate } from "@/components/jobs/format";
import { ReferralAvailableBadge } from "@/components/jobs/ReferralAvailableBadge";
import { publicJobPath } from "@/lib/jobs/paths";
import type { PublicJobCard as PublicJobCardData } from "@/lib/jobs/publicJobsApi";

/**
 * One row of the Public_Job_Board table (public-job-board 1.2, 1.3): title,
 * company, location or remote, seniority and closing date. Job text is shown
 * as written (6.2). Nothing about the poster or the company's link.
 */
export function PublicJobCard({ job }: { job: PublicJobCardData }) {
  const { t, i18n } = useTranslation();
  return (
    <tr
      className="hover:bg-muted/50 border-b last:border-b-0"
      data-testid="public-job-card"
    >
      <td className="px-3 py-2.5 align-top">
        <div className="flex flex-wrap items-center gap-2">
          <Link
            to={publicJobPath(job.id)}
            className="font-semibold break-words underline-offset-4 hover:underline"
          >
            <BidiText>{job.title}</BidiText>
          </Link>
          {job.referral_available && <ReferralAvailableBadge />}
        </div>
      </td>
      <td className="text-muted-foreground px-3 py-2.5 align-top">
        <BidiText>{job.company_name}</BidiText>
      </td>
      <td className="text-muted-foreground px-3 py-2.5 align-top">
        <span className="flex flex-wrap gap-x-2">
          {job.location ? <BidiText>{job.location}</BidiText> : null}
          {job.is_remote ? <span>{t("jobs.fields.isRemote")}</span> : null}
        </span>
      </td>
      <td className="text-muted-foreground px-3 py-2.5 align-top">
        {t(`jobs.seniority.${job.seniority}`)}
      </td>
      <td className="text-muted-foreground px-3 py-2.5 align-top whitespace-nowrap tabular-nums">
        {formatDate(job.expiry_date, i18n.language)}
      </td>
    </tr>
  );
}
