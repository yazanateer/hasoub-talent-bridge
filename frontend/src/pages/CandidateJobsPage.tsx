import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { JobCard } from "@/components/jobs/JobCard";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { JobFilters } from "@/components/jobs/JobFilters";
import { Button, buttonVariants } from "@/components/ui/button";
import { CANDIDATE_APPLICATIONS_PATH } from "@/lib/applications/paths";
import { browsingErrorKey, errorCode } from "@/lib/jobs/errors";
import type { CandidateJobFilters } from "@/lib/jobs/jobsApi";
import { candidateJobPath } from "@/lib/jobs/paths";
import { useCandidateJobs } from "@/lib/jobs/useCandidateJobs";

/**
 * Open jobs for an Approved_Active Candidate. Apply lives on the job detail page
 * (applications-external-flow); no score or band is shown here.
 */
export function CandidateJobsPage() {
  const { t } = useTranslation();
  const [filters, setFilters] = useState<CandidateJobFilters>({});
  const jobs = useCandidateJobs(filters);
  const items = jobs.data?.pages.flatMap((page) => page.items) ?? [];
  const notAvailable =
    jobs.isError && errorCode(jobs.error) === "browsing_not_available";

  return (
    <Page>
      <PageHeader
        title={t("jobs.candidate.title")}
        actions={
          <Link
            to={CANDIDATE_APPLICATIONS_PATH}
            className={buttonVariants({ variant: "outline", size: "lg" })}
          >
            {t("applications.title")}
          </Link>
        }
      />
      {notAvailable ? (
        <p
          className="bg-card rounded-lg border p-4"
          data-testid="browsing-not-available"
        >
          {t("jobs.candidate.notAvailable")}
        </p>
      ) : (
        <>
          <JobFilters
            variant="candidate"
            value={filters}
            onChange={setFilters}
          />
          {jobs.isPending ? (
            <LoadingState />
          ) : jobs.isError ? (
            <ErrorState
              message={t(browsingErrorKey(jobs.error))}
              onRetry={() => void jobs.refetch()}
            />
          ) : items.length === 0 ? (
            <EmptyState title={t("jobs.candidate.empty")} />
          ) : (
            <ul className="grid gap-4 lg:grid-cols-2">
              {items.map((job) => (
                <li key={job.id}>
                  <JobCard job={job} to={candidateJobPath(job.id)} />
                </li>
              ))}
            </ul>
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
        </>
      )}
    </Page>
  );
}

export default CandidateJobsPage;
