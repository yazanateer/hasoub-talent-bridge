import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { JobCard } from "@/components/jobs/JobCard";
import { JobFilters } from "@/components/jobs/JobFilters";
import { Button } from "@/components/ui/button";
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
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-4 p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold">{t("jobs.candidate.title")}</h1>
        <Link
          to={CANDIDATE_APPLICATIONS_PATH}
          className="text-primary underline-offset-4 hover:underline"
        >
          {t("applications.title")}
        </Link>
      </div>
      {notAvailable ? (
        <p
          className="rounded-lg border p-4"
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
            <p role="status">{t("common.loading")}</p>
          ) : jobs.isError ? (
            <p role="alert" className="text-destructive">
              {t(browsingErrorKey(jobs.error))}
            </p>
          ) : items.length === 0 ? (
            <p className="text-muted-foreground">{t("jobs.candidate.empty")}</p>
          ) : (
            <ul className="flex flex-col gap-3">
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
              disabled={jobs.isFetchingNextPage}
              onClick={() => void jobs.fetchNextPage()}
            >
              {t("jobs.actions.loadMore")}
            </Button>
          )}
        </>
      )}
    </main>
  );
}

export default CandidateJobsPage;
