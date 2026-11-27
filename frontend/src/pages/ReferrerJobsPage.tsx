import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { JobCard } from "@/components/jobs/JobCard";
import { JobStatusControls } from "@/components/jobs/JobStatusControls";
import { ReferralCountSlot } from "@/components/jobs/ReferralCountSlot";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { ReferrerGate } from "@/components/referrers/ReferrerGate";
import { Plus } from "lucide-react";

import { Button, buttonVariants } from "@/components/ui/button";
import { jobErrorKey } from "@/lib/jobs/errors";
import { REFERRER_JOB_NEW_PATH, referrerJobEditPath } from "@/lib/jobs/paths";
import {
  useChangeReferrerJobStatus,
  useReferrerJobs,
} from "@/lib/jobs/useReferrerJobs";

function ReferrerJobsList() {
  const { t } = useTranslation();
  const jobs = useReferrerJobs({ enabled: true });
  const changeStatus = useChangeReferrerJobStatus();
  const [statusError, setStatusError] = useState<string | null>(null);

  const items = jobs.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <Page>
      <PageHeader
        title={t("jobs.referrer.title")}
        actions={
          <Link
            to={REFERRER_JOB_NEW_PATH}
            className={buttonVariants({ variant: "brand", size: "lg" })}
          >
            <Plus aria-hidden="true" data-icon="inline-start" />
            {t("jobs.actions.create")}
          </Link>
        }
      />
      {statusError && (
        <p role="alert" className="text-destructive text-sm">
          {t(statusError)}
        </p>
      )}
      {jobs.isPending ? (
        <LoadingState />
      ) : jobs.isError ? (
        <ErrorState
          message={t(jobErrorKey(jobs.error))}
          onRetry={() => void jobs.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title={t("jobs.referrer.empty")}
          action={
            <Link
              to={REFERRER_JOB_NEW_PATH}
              className={buttonVariants({ variant: "outline" })}
            >
              {t("jobs.actions.create")}
            </Link>
          }
        />
      ) : (
        <ul className="grid gap-4 lg:grid-cols-2">
          {items.map((job) => (
            <li key={job.id}>
              <JobCard job={job}>
                <ReferralCountSlot count={job.referral_count} />
                <div data-actions className="flex flex-wrap items-center gap-2">
                  {job.status !== "Closed" && (
                    <Link
                      to={referrerJobEditPath(job.id)}
                      className="text-brand text-sm font-medium underline-offset-4 hover:underline"
                    >
                      {t("jobs.actions.edit")}
                    </Link>
                  )}
                  <JobStatusControls
                    allowed={job.allowed_transitions}
                    pending={changeStatus.isPending}
                    onChange={(status) => {
                      setStatusError(null);
                      changeStatus.mutate(
                        { jobId: job.id, status },
                        // The server is the authority: a rejected change shows
                        // why, and the list is refreshed either way.
                        {
                          onError: (error) =>
                            setStatusError(jobErrorKey(error)),
                        },
                      );
                    }}
                  />
                </div>
              </JobCard>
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
    </Page>
  );
}

/** Own referral jobs, only for an Approved Referrer (18.2, 18.3). */
export function ReferrerJobsPage() {
  return (
    <ReferrerGate>
      <ReferrerJobsList />
    </ReferrerGate>
  );
}

export default ReferrerJobsPage;
