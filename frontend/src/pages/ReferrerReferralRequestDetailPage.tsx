import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDateTime } from "@/components/jobs/format";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { DetailsUnavailable } from "@/components/referrals/DetailsUnavailable";
import { ReferralStatusBadge } from "@/components/referrals/ReferralStatusBadge";
import { ReferrerResponseControls } from "@/components/referrals/ReferrerResponseControls";
import { referralErrorKey } from "@/lib/referrals/errors";
import { REFERRER_REFERRALS_PATH } from "@/lib/referrals/paths";
import { TERMINAL_REFERRAL_STATUSES } from "@/lib/referrals/schemas";
import { useReferrerReferralRequest } from "@/lib/referrals/useReferrerReferralRequests";
import { REFERRER_THREADS_PATH } from "@/lib/threads/paths";

/**
 * One Forwarded_Request for its Referrer: the Candidate's full name, the job and
 * the status, with the response controls while it is ``Sent_To_Referrer`` (12.9).
 * No other Candidate detail and no Candidate control exist here (12.10); the
 * conversation link goes to the Referrer to HL threads (12.11).
 */
export function ReferrerReferralRequestDetailPage() {
  const { t, i18n } = useTranslation();
  const { requestId } = useParams();
  const request = useReferrerReferralRequest(requestId);
  const crumbs = useRouteBreadcrumbs();

  const back = (
    <Link
      to={REFERRER_REFERRALS_PATH}
      className="text-brand font-medium underline-offset-4 hover:underline"
    >
      {t("referrals.detail.backReferrer")}
    </Link>
  );

  if (request.isPending) {
    return (
      <Page>
        <LoadingState />
      </Page>
    );
  }
  if (request.isError) {
    return (
      <Page>
        <ErrorState
          message={t(referralErrorKey(request.error))}
          onRetry={() => void request.refetch()}
        />
        {back}
      </Page>
    );
  }
  const current = request.data;
  const terminal = TERMINAL_REFERRAL_STATUSES.includes(current.status);

  return (
    <Page>
      <PageHeader
        breadcrumbs={crumbs}
        title={t("referrals.detail.referrerTitle")}
        meta={
          <>
            <ReferralStatusBadge status={current.status} />
            {back}
          </>
        }
      />
      <Panel title={t("referrals.detail.context")}>
        <dl className="wide:grid-cols-[minmax(10rem,auto)_1fr] grid gap-x-6 gap-y-3 text-sm">
          <dt className="text-muted-foreground">
            {t("referrals.referrer.candidate")}
          </dt>
          <dd data-testid="candidate-name">
            {current.candidate_details_available &&
            current.candidate_full_name ? (
              <BidiText>{current.candidate_full_name}</BidiText>
            ) : (
              <DetailsUnavailable />
            )}
          </dd>
          <dt className="text-muted-foreground">{t("referrals.detail.job")}</dt>
          <dd>
            {current.job_details_available && current.job_title ? (
              <BidiText>{current.job_title}</BidiText>
            ) : (
              <DetailsUnavailable />
            )}
          </dd>
          <dt className="text-muted-foreground">
            {t("referrals.detail.company")}
          </dt>
          <dd>
            {current.job_details_available && current.job_company_name ? (
              <BidiText>{current.job_company_name}</BidiText>
            ) : (
              <DetailsUnavailable />
            )}
          </dd>
          <dt className="text-muted-foreground">
            {t("referrals.detail.forwarded")}
          </dt>
          <dd>{formatDateTime(current.forwarded_at, i18n.language)}</dd>
        </dl>
      </Panel>
      <Panel title={t("referrals.detail.actions")}>
        {terminal ? (
          <p className="text-muted-foreground text-sm">
            {t("referrals.detail.noActions")}
          </p>
        ) : (
          <ReferrerResponseControls
            requestId={current.id}
            status={current.status}
          />
        )}
        <Link
          to={REFERRER_THREADS_PATH}
          className="text-brand self-start text-sm font-medium underline-offset-4 hover:underline"
        >
          {t("referrals.detail.messageHl")}
        </Link>
      </Panel>
    </Page>
  );
}

export default ReferrerReferralRequestDetailPage;
