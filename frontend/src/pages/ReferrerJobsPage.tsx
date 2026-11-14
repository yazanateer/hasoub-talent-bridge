import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { JobCard } from "@/components/jobs/JobCard";
import { JobStatusControls } from "@/components/jobs/JobStatusControls";
import { ReferralCountSlot } from "@/components/jobs/ReferralCountSlot";
import { ReferrerGate } from "@/components/referrers/ReferrerGate";
import { Button } from "@/components/ui/button";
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
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-4 p-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="text-2xl font-semibold">{t("jobs.referrer.title")}</h1>
        <Link
          to={REFERRER_JOB_NEW_PATH}
          className="bg-primary text-primary-foreground rounded-lg px-3 py-1.5 text-sm font-medium"
        >
          {t("jobs.actions.create")}
        </Link>
      </div>
      {statusError && (
        <p role="alert" className="text-destructive text-sm">
          {t(statusError)}
        </p>
      )}
      {jobs.isPending ? (
        <p role="status">{t("common.loading")}</p>
      ) : jobs.isError ? (
        <p role="alert" className="text-destructive">
          {t(jobErrorKey(jobs.error))}
        </p>
      ) : items.length === 0 ? (
        <p className="text-muted-foreground">{t("jobs.referrer.empty")}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((job) => (
            <li key={job.id}>
              <JobCard job={job}>
                <ReferralCountSlot count={job.referral_count} />
                <div className="flex flex-wrap items-center gap-2">
                  {job.status !== "Closed" && (
                    <Link
                      to={referrerJobEditPath(job.id)}
                      className="text-primary text-sm underline-offset-4 hover:underline"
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
          disabled={jobs.isFetchingNextPage}
          onClick={() => void jobs.fetchNextPage()}
        >
          {t("jobs.actions.loadMore")}
        </Button>
      )}
    </main>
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
