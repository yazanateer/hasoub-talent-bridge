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
import { ForwardDeclineControls } from "@/components/referrals/ForwardDeclineControls";
import { ReferralHistoryList } from "@/components/referrals/ReferralHistoryList";
import { ReferralStatusBadge } from "@/components/referrals/ReferralStatusBadge";
import { referralErrorKey } from "@/lib/referrals/errors";
import { ADMIN_REFERRALS_PATH } from "@/lib/referrals/paths";
import { useAdminReferralRequest } from "@/lib/referrals/useAdminReferralRequests";

/**
 * One referral request for HL: Candidate and Job context, the full history and
 * the Forward and Decline controls (12.8). A field a peer could not supply shows
 * the "details unavailable" placeholder, separately for Job and Candidate (12.14).
 */
export function AdminReferralRequestDetailPage() {
  const { t, i18n } = useTranslation();
  const { requestId } = useParams();
  const request = useAdminReferralRequest(requestId);
  const crumbs = useRouteBreadcrumbs();

  const back = (
    <Link
      to={ADMIN_REFERRALS_PATH}
      className="text-brand font-medium underline-offset-4 hover:underline"
    >
      {t("referrals.detail.backAdmin")}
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
  const jobKnown = current.job_details_available;
  const candidateKnown = current.candidate_details_available;

  return (
    <Page width="wide">
      <PageHeader
        breadcrumbs={crumbs}
        title={t("referrals.detail.adminTitle")}
        meta={
          <>
            <ReferralStatusBadge status={current.status} />
            {back}
          </>
        }
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section
          aria-label={t("referrals.detail.actions")}
          className="bg-card flex flex-col gap-3 rounded-lg border p-4 lg:order-last"
        >
          <h2 className="text-sm font-semibold">
            {t("referrals.detail.actions")}
          </h2>
          <ForwardDeclineControls
            requestId={current.id}
            status={current.status}
          />
        </section>
        <div className="flex min-w-0 flex-col gap-6">
          <Panel title={t("referrals.detail.context")}>
            <dl className="wide:grid-cols-[minmax(10rem,auto)_1fr] grid gap-x-6 gap-y-3 text-sm">
              <dt className="text-muted-foreground">
                {t("referrals.detail.candidate")}
              </dt>
              <dd data-testid="candidate-name">
                {candidateKnown && current.candidate_full_name ? (
                  <BidiText>{current.candidate_full_name}</BidiText>
                ) : (
                  <DetailsUnavailable />
                )}
              </dd>
              <dt className="text-muted-foreground">
                {t("referrals.detail.lifecycle")}
              </dt>
              <dd>
                {candidateKnown && current.candidate_lifecycle_state ? (
                  t(`candidate.states.${current.candidate_lifecycle_state}`)
                ) : (
                  <DetailsUnavailable />
                )}
              </dd>
              <dt className="text-muted-foreground">
                {t("referrals.detail.candidateAccount")}
              </dt>
              <dd dir="ltr" className="text-start font-mono text-xs break-all">
                {current.candidate_account_id}
              </dd>
              <dt className="text-muted-foreground">
                {t("referrals.detail.job")}
              </dt>
              <dd data-testid="job-title">
                {jobKnown && current.job_title ? (
                  <BidiText>{current.job_title}</BidiText>
                ) : (
                  <DetailsUnavailable />
                )}
              </dd>
              <dt className="text-muted-foreground">
                {t("referrals.detail.company")}
              </dt>
              <dd>
                {jobKnown && current.job_company_name ? (
                  <BidiText>{current.job_company_name}</BidiText>
                ) : (
                  <DetailsUnavailable />
                )}
              </dd>
              <dt className="text-muted-foreground">
                {t("referrals.detail.jobOpen")}
              </dt>
              <dd>
                {jobKnown && current.job_is_open !== null ? (
                  t(
                    current.job_is_open
                      ? "referrals.detail.yes"
                      : "referrals.detail.no",
                  )
                ) : (
                  <DetailsUnavailable />
                )}
              </dd>
              <dt className="text-muted-foreground">
                {t("referrals.detail.created")}
              </dt>
              <dd>{formatDateTime(current.created_at, i18n.language)}</dd>
              <dt className="text-muted-foreground">
                {t("referrals.detail.lastChange")}
              </dt>
              <dd>
                {formatDateTime(current.status_changed_at, i18n.language)}
              </dd>
              {current.forwarded_at && (
                <>
                  <dt className="text-muted-foreground">
                    {t("referrals.detail.forwarded")}
                  </dt>
                  <dd>{formatDateTime(current.forwarded_at, i18n.language)}</dd>
                </>
              )}
              {current.owning_referrer_account_id && (
                <>
                  <dt className="text-muted-foreground">
                    {t("referrals.detail.owningReferrer")}
                  </dt>
                  <dd
                    dir="ltr"
                    className="text-start font-mono text-xs break-all"
                  >
                    {current.owning_referrer_account_id}
                  </dd>
                </>
              )}
            </dl>
          </Panel>
          <Panel title={t("referrals.history.title")}>
            <ReferralHistoryList entries={current.history} full />
          </Panel>
        </div>
      </div>
    </Page>
  );
}

export default AdminReferralRequestDetailPage;
