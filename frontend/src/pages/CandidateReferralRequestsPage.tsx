import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDateTime } from "@/components/jobs/format";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { DetailsUnavailable } from "@/components/referrals/DetailsUnavailable";
import { ReferralStatusBadge } from "@/components/referrals/ReferralStatusBadge";
import { Button, buttonVariants } from "@/components/ui/button";
import { CANDIDATE_JOBS_PATH } from "@/lib/jobs/paths";
import { candidateReferralPath } from "@/lib/referrals/paths";
import type { ReferralCandidate } from "@/lib/referrals/schemas";
import { useCandidateReferralRequests } from "@/lib/referrals/useCandidateReferralRequests";

function ReferralCard({ request }: { request: ReferralCandidate }) {
  const { t, i18n } = useTranslation();
  return (
    <li
      data-testid="referral-card"
      className="bg-card flex flex-col gap-3 rounded-lg border p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 flex-col">
          <h2 className="font-semibold">
            {request.job_details_available && request.job_title ? (
              <Link
                to={candidateReferralPath(request.id)}
                className="underline-offset-4 hover:underline"
              >
                <BidiText>{request.job_title}</BidiText>
              </Link>
            ) : (
              <Link
                to={candidateReferralPath(request.id)}
                className="underline-offset-4 hover:underline"
              >
                <DetailsUnavailable />
              </Link>
            )}
          </h2>
          {request.job_company_name && (
            <BidiText className="text-muted-foreground text-sm">
              {request.job_company_name}
            </BidiText>
          )}
        </div>
        <ReferralStatusBadge status={request.status} audience="candidate" />
      </div>
      <p className="text-muted-foreground text-sm">
        {t("referrals.list.lastChange")}:{" "}
        <time dateTime={request.status_changed_at}>
          {formatDateTime(request.status_changed_at, i18n.language)}
        </time>
      </p>
    </li>
  );
}

/**
 * The Candidate's own referral requests, most recently changed first, with the
 * job, company, status label and last change (12.6). No Referrer data exists in
 * this view (12.10).
 */
export function CandidateReferralRequestsPage() {
  const { t } = useTranslation();
  const requests = useCandidateReferralRequests();
  const items = requests.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <Page>
      <PageHeader title={t("referrals.title")} />
      {requests.isPending ? (
        <LoadingState />
      ) : requests.isError ? (
        <ErrorState
          message={t("referrals.loadError")}
          onRetry={() => void requests.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState
          title={t("referrals.empty.candidate")}
          description={t("referrals.empty.candidateHint")}
          action={
            <Link
              to={CANDIDATE_JOBS_PATH}
              className={buttonVariants({ variant: "outline" })}
            >
              {t("applications.browseJobs")}
            </Link>
          }
        />
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((request) => (
            <ReferralCard key={request.id} request={request} />
          ))}
        </ul>
      )}
      {requests.hasNextPage && (
        <Button
          variant="outline"
          className="self-start"
          disabled={requests.isFetchingNextPage}
          onClick={() => void requests.fetchNextPage()}
        >
          {t("common.loadMore")}
        </Button>
      )}
    </Page>
  );
}

export default CandidateReferralRequestsPage;
