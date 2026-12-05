import { ExternalLink } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { Panel } from "@/components/patterns/Panel";
import type { ExternalLinkage } from "@/lib/externalJobs/externalJobsApi";
import { adminExternalReviewItemPath } from "@/lib/externalJobs/paths";

/**
 * Where a Linked_Job came from, on the HL_Admin job detail only (16.11, 16.12).
 * No Candidate, Referrer or public page receives this block.
 */
export function ExternalLinkagePanel({
  linkage,
}: {
  linkage: ExternalLinkage;
}) {
  const { t } = useTranslation();
  return (
    <Panel
      title={t("externalJobs.linkage.title")}
      description={t("externalJobs.linkage.description")}
      testId="external-linkage"
    >
      <dl className="wide:grid-cols-[minmax(10rem,auto)_1fr] grid gap-x-6 gap-y-3 text-sm">
        <dt className="text-muted-foreground">
          {t("externalJobs.linkage.provider")}
        </dt>
        <dd>{t(`externalJobs.provider.${linkage.provider}`)}</dd>
        <dt className="text-muted-foreground">
          {t("externalJobs.linkage.company")}
        </dt>
        <dd>
          <BidiText>{linkage.external_company}</BidiText>
        </dd>
      </dl>
      <div className="flex flex-wrap gap-x-6 gap-y-2 text-sm">
        <a
          href={linkage.canonical_source_url}
          target="_blank"
          rel="noopener noreferrer"
          referrerPolicy="no-referrer"
          className="text-primary inline-flex min-h-11 items-center gap-1 font-medium underline-offset-4 hover:underline"
        >
          {t("externalJobs.linkage.openSource")}
          <ExternalLink
            aria-hidden="true"
            className="size-4 rtl:-scale-x-100"
          />
          <span className="sr-only">{t("externalJobs.detail.newTab")}</span>
        </a>
        <Link
          to={adminExternalReviewItemPath(linkage.review_item_id)}
          className="text-primary inline-flex min-h-11 items-center font-medium underline-offset-4 hover:underline"
        >
          {t("externalJobs.linkage.reviewItem")}
        </Link>
      </div>
    </Panel>
  );
}
