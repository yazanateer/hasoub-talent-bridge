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
import { ReferralHistoryList } from "@/components/referrals/ReferralHistoryList";
import { ReferralStatusBadge } from "@/components/referrals/ReferralStatusBadge";
import { referralErrorKey } from "@/lib/referrals/errors";
import { CANDIDATE_REFERRALS_PATH } from "@/lib/referrals/paths";
import {
  useCandidateReferralHistory,
  useCandidateReferralRequest,
} from "@/lib/referrals/useCandidateReferralRequests";
import { CANDIDATE_THREADS_PATH } from "@/lib/threads/paths";

/**
 * One of the Candidate's referral requests: job, status and its history as
 * status, actor Role and time (12.6). No Referrer identity and no way to reach
 * the Referrer; the conversation link goes to the Candidate to HL threads
 * (12.10, 12.11).
 */
export function CandidateReferralRequestDetailPage() {
  const { t, i18n } = useTranslation();
  const { requestId } = useParams();
  const request = useCandidateReferralRequest(requestId);
  const history = useCandidateReferralHistory(requestId);
  const crumbs = useRouteBreadcrumbs();

  const back = (
    <Link
      to={CANDIDATE_REFERRALS_PATH}
      className="text-brand font-medium underline-offset-4 hover:underline"
    >
      {t("referrals.detail.backCandidate")}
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

  return (
    <Page>
      <PageHeader
        breadcrumbs={crumbs}
        title={
          current.job_title ? (
            <BidiText>{current.job_title}</BidiText>
          ) : (
            t("referrals.detail.candidateTitle")
          )
        }
        documentTitle={current.job_title ?? undefined}
        meta={
          <>
            <ReferralStatusBadge status={current.status} audience="candidate" />
            {back}
          </>
        }
      />
      <Panel title={t("referrals.detail.context")}>
        <dl className="wide:grid-cols-[minmax(10rem,auto)_1fr] grid gap-x-6 gap-y-3 text-sm">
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
            {t("referrals.detail.created")}
          </dt>
          <dd>{formatDateTime(current.created_at, i18n.language)}</dd>
          <dt className="text-muted-foreground">
            {t("referrals.detail.lastChange")}
          </dt>
          <dd>{formatDateTime(current.status_changed_at, i18n.language)}</dd>
        </dl>
        <Link
          to={CANDIDATE_THREADS_PATH}
          className="text-brand self-start text-sm font-medium underline-offset-4 hover:underline"
        >
          {t("referrals.detail.messageHl")}
        </Link>
      </Panel>
      <Panel title={t("referrals.history.title")}>
        {history.isPending ? (
          <LoadingState />
        ) : history.isError ? (
          <ErrorState
            message={t(referralErrorKey(history.error))}
            onRetry={() => void history.refetch()}
          />
        ) : (
          <ReferralHistoryList entries={history.data} audience="candidate" />
        )}
      </Panel>
    </Page>
  );
}

export default CandidateReferralRequestDetailPage;
