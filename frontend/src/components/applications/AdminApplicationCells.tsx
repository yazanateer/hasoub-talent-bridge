import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import type { ApplicationAdminItem } from "@/lib/applications/schemas";
import { adminCandidateFilePath } from "@/lib/candidates/paths";

/** Whose application it is, with a link to the candidate file; degraded when unavailable. */
export function CandidateCell({ item }: { item: ApplicationAdminItem }) {
  const { t } = useTranslation();
  if (item.candidate === null) {
    return (
      <span className="flex flex-col">
        <span className="text-muted-foreground">
          {t("applications.candidateUnavailable")}
        </span>
        <span dir="ltr" className="font-mono text-xs">
          {item.candidate_account_id}
        </span>
      </span>
    );
  }
  return (
    <span data-actions className="flex flex-col">
      <BidiText>{item.candidate.full_name}</BidiText>
      <Link
        to={adminCandidateFilePath(item.candidate.record_id)}
        className="text-primary text-xs underline-offset-4 hover:underline"
      >
        {t("applications.admin.candidateFile")}
      </Link>
    </span>
  );
}

/** The job's title and company; degraded when the job details are unavailable. */
export function JobCell({ item }: { item: ApplicationAdminItem }) {
  const { t } = useTranslation();
  if (item.job === null) {
    return (
      <span className="flex flex-col">
        <span className="text-muted-foreground">
          {t("applications.detailsUnavailable")}
        </span>
        <span dir="ltr" className="font-mono text-xs">
          {item.job_id}
        </span>
      </span>
    );
  }
  return (
    <span className="flex flex-col">
      <BidiText>{item.job.title}</BidiText>
      <BidiText className="text-muted-foreground text-xs">
        {item.job.company_name}
      </BidiText>
    </span>
  );
}
