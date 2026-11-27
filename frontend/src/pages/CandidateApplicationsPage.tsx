import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { ApplicationStatusActions } from "@/components/applications/ApplicationStatusActions";
import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";
import { BidiText } from "@/components/BidiText";
import { formatDateTime } from "@/components/jobs/format";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { Button, buttonVariants } from "@/components/ui/button";
import { applicationErrorKey } from "@/lib/applications/errors";
import { safeHttpUrl } from "@/lib/applications/links";
import type { ApplicationCandidate } from "@/lib/applications/schemas";
import { useCandidateApplications } from "@/lib/applications/useCandidateApplications";
import { CANDIDATE_JOBS_PATH, candidateJobPath } from "@/lib/jobs/paths";

function ApplicationCard({
  application,
}: {
  application: ApplicationCandidate;
}) {
  const { t, i18n } = useTranslation();
  const job = application.job;
  const link = job?.is_open ? safeHttpUrl(job.application_link) : null;
  return (
    <li
      data-testid="application-card"
      className="bg-card flex flex-col gap-3 rounded-lg border p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        {job ? (
          <div className="flex flex-col">
            <h2 className="font-semibold">
              <BidiText>{job.title}</BidiText>
            </h2>
            <BidiText className="text-muted-foreground text-sm">
              {job.company_name}
            </BidiText>
          </div>
        ) : (
          <p className="text-muted-foreground text-sm">
            {t("applications.detailsUnavailable")}
          </p>
        )}
        <ApplicationStatusBadge status={application.status} />
      </div>
      <p className="text-muted-foreground text-sm">
        {t("applications.list.lastChange")}:{" "}
        {formatDateTime(application.status_changed_at, i18n.language)}
      </p>
      {job?.is_open && (
        <div data-actions className="flex flex-wrap gap-4 text-sm">
          <Link
            to={candidateJobPath(application.job_id)}
            className="text-brand font-medium underline-offset-4 hover:underline"
          >
            {t("applications.list.viewJob")}
          </Link>
          {link && (
            <a
              href={link}
              target="_blank"
              rel="noopener noreferrer"
              className="text-brand font-medium underline-offset-4 hover:underline"
            >
              {t("applications.openLink")}
            </a>
          )}
        </div>
      )}
      <ApplicationStatusActions application={application} />
    </li>
  );
}

/**
 * The Candidate's own applications in every status, with the stage actions
 * the server allows. Stale applications stay listed with a reactivation group.
 * No score or band is shown here.
 */
export function CandidateApplicationsPage() {
  const { t } = useTranslation();
  const applications = useCandidateApplications();
  const items = applications.data?.pages.flatMap((page) => page.items) ?? [];

  const browse = (
    <Link
      to={CANDIDATE_JOBS_PATH}
      className={buttonVariants({ variant: "outline", size: "lg" })}
    >
      {t("applications.browseJobs")}
    </Link>
  );

  return (
    <Page>
      <PageHeader title={t("applications.title")} actions={browse} />
      {applications.isPending ? (
        <LoadingState />
      ) : applications.isError ? (
        <ErrorState
          message={t(applicationErrorKey(applications.error))}
          onRetry={() => void applications.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState title={t("applications.empty")} />
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((application) => (
            <ApplicationCard key={application.id} application={application} />
          ))}
        </ul>
      )}
      {applications.hasNextPage && (
        <Button
          variant="outline"
          className="self-start"
          disabled={applications.isFetchingNextPage}
          onClick={() => void applications.fetchNextPage()}
        >
          {t("jobs.actions.loadMore")}
        </Button>
      )}
    </Page>
  );
}

export default CandidateApplicationsPage;
