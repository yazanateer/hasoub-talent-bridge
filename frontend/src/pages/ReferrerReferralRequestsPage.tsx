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
import { Button } from "@/components/ui/button";
import { referrerReferralPath } from "@/lib/referrals/paths";
import type { ReferralReferrer } from "@/lib/referrals/schemas";
import { useReferrerReferralRequests } from "@/lib/referrals/useReferrerReferralRequests";

function ForwardedCard({ request }: { request: ReferralReferrer }) {
  const { t, i18n } = useTranslation();
  return (
    <li
      data-testid="referrer-referral-card"
      className="bg-card flex flex-col gap-3 rounded-lg border p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex min-w-0 flex-col">
          <h2 className="font-semibold">
            <Link
              to={referrerReferralPath(request.id)}
              className="underline-offset-4 hover:underline"
            >
              {request.candidate_details_available &&
              request.candidate_full_name ? (
                <BidiText>{request.candidate_full_name}</BidiText>
              ) : (
                <DetailsUnavailable />
              )}
            </Link>
          </h2>
          {request.job_details_available && request.job_title ? (
            <span className="text-muted-foreground text-sm">
              <BidiText>{request.job_title}</BidiText>
              {request.job_company_name && (
                <>
                  {" · "}
                  <BidiText>{request.job_company_name}</BidiText>
                </>
              )}
            </span>
          ) : (
            <DetailsUnavailable />
          )}
        </div>
        <ReferralStatusBadge status={request.status} />
      </div>
      <p className="text-muted-foreground text-sm">
        {t("referrals.list.forwarded")}:{" "}
        <time dateTime={request.forwarded_at}>
          {formatDateTime(request.forwarded_at, i18n.language)}
        </time>
      </p>
    </li>
  );
}

/**
 * The requests HL forwarded to this Referrer, newest forward first (12.9), each
 * with the Candidate's full name, the job and the status label only (12.10).
 */
export function ReferrerReferralRequestsPage() {
  const { t } = useTranslation();
  const requests = useReferrerReferralRequests();
  const items = requests.data?.pages.flatMap((page) => page.items) ?? [];

  return (
    <Page>
      <PageHeader title={t("referrals.referrer.title")} />
      {requests.isPending ? (
        <LoadingState />
      ) : requests.isError ? (
        <ErrorState
          message={t("referrals.loadError")}
          onRetry={() => void requests.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState title={t("referrals.empty.referrer")} />
      ) : (
        <ul className="flex flex-col gap-3">
          {items.map((request) => (
            <ForwardedCard key={request.id} request={request} />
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

export default ReferrerReferralRequestsPage;
