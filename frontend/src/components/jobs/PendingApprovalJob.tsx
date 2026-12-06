import { isAxiosError } from "axios";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BandBadge } from "@/components/BandBadge";
import { BidiText } from "@/components/BidiText";
import { formatDate } from "@/components/jobs/format";
import { ReferralAvailableBadge } from "@/components/jobs/ReferralAvailableBadge";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { rememberReturnLocation } from "@/lib/auth/returnLocation";
import {
  CANDIDATE_CV_PATH,
  CANDIDATE_REGISTER_PATH,
} from "@/lib/candidates/paths";
import { useCandidateRecord } from "@/lib/candidates/useCandidate";
import { errorCode } from "@/lib/jobs/errors";
import { type NextStep, nextStep } from "@/lib/jobs/nextStep";
import { CANDIDATE_JOBS_PATH, candidateJobPath } from "@/lib/jobs/paths";
import { usePublicJob } from "@/lib/jobs/usePublicJobs";
import { isNotConfirmed } from "@/lib/matching/matchingApi";
import { useOwnMatch } from "@/lib/matching/useMatching";
import { CANDIDATE_SCHEDULING_PATH } from "@/lib/scheduling/paths";

const linkClass =
  "text-brand inline-flex min-h-11 items-center font-medium underline-offset-4 hover:underline";

function Item({
  label,
  testId,
  children,
}: {
  label: string;
  testId: string;
  children: ReactNode;
}) {
  return (
    <div data-testid={testId} className="flex flex-col gap-1">
      <h3 className="text-sm font-semibold">{label}</h3>
      {children}
    </div>
  );
}

function NextStepLink({ step, jobId }: { step: NextStep; jobId: string }) {
  const { t } = useTranslation();
  const label = t(`publicJobs.pending.nextStep.${step}.text`);
  const heading = (
    <span className="text-muted-foreground text-xs">
      {t("publicJobs.pending.nextStep.label")}
    </span>
  );
  if (step === "wait") {
    return (
      <p data-testid="next-step-wait" className="flex flex-col gap-1 text-sm">
        {heading}
        {label}
      </p>
    );
  }
  const target =
    step === "register"
      ? CANDIDATE_REGISTER_PATH
      : step === "cv"
        ? CANDIDATE_CV_PATH
        : CANDIDATE_SCHEDULING_PATH;
  return (
    <div
      data-testid={`next-step-${step}`}
      className="flex flex-col gap-1 text-sm"
    >
      {heading}
      <Link
        to={target}
        className={linkClass}
        onClick={() => {
          if (step === "register") {
            rememberReturnLocation(candidateJobPath(jobId), { force: true });
          }
        }}
      >
        {label}
      </Link>
      {step === "scheduling" && (
        <p className="text-muted-foreground text-xs">
          {t("publicJobs.pending.nextStep.scheduling.note")}
        </p>
      )}
    </div>
  );
}

function MatchItem({
  match,
  notConfirmed,
}: {
  match: ReturnType<typeof useOwnMatch>;
  notConfirmed: boolean;
}) {
  const { t } = useTranslation();
  let body: ReactNode = null;
  if (notConfirmed) {
    body = (
      <p className="text-muted-foreground text-sm">
        {t("publicJobs.pending.noCvYet")}
      </p>
    );
  } else if (match.isSuccess && !isNotConfirmed(match.data)) {
    body = (
      <>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <BandBadge band={match.data.band} />
        </div>
        <p className="text-muted-foreground text-xs">
          {t("matching.bandGuide")}
        </p>
      </>
    );
  } else if (match.isError) {
    body = (
      <p className="text-muted-foreground text-sm">
        {t(
          isAxiosError(match.error) && match.error.response?.status === 404
            ? "publicJobs.pending.noMatchYet"
            : "publicJobs.pending.matchUnavailable",
        )}
      </p>
    );
  }
  return (
    <Item label={t("publicJobs.pending.matchLabel")} testId="own-band">
      {body}
    </Item>
  );
}

/**
 * A job for a Candidate HL has not approved yet (public-job-board 3.6, 3.9,
 * 3.10): the Public_Job_Fields, a message that applying opens after approval
 * with the next step, the Candidate's own band once their CV is confirmed, and
 * no apply action.
 */
export function PendingApprovalJob({ jobId }: { jobId: string }) {
  const { t, i18n } = useTranslation();
  const job = usePublicJob(jobId);
  const record = useCandidateRecord();
  const match = useOwnMatch(jobId);
  const hasRecord = record.isSuccess && record.data !== null;
  const matchMissing =
    match.isError &&
    isAxiosError(match.error) &&
    match.error.response?.status === 404;
  // Approval status and the next step need the record, and the CV state once
  // there is a record. Until both are known no control is rendered (9.7).
  const statusFailed =
    record.isError || (hasRecord && match.isError && !matchMissing);
  const statusPending =
    !statusFailed && (record.isPending || (hasRecord && match.isPending));
  const notConfirmed =
    !hasRecord || (match.isSuccess && isNotConfirmed(match.data));
  const step: NextStep | null =
    statusFailed || statusPending
      ? null
      : nextStep({
          hasRecord,
          cvConfirmed: !notConfirmed,
          lifecycle: record.data?.lifecycle_state ?? null,
        });

  if (job.isPending) {
    return (
      <Page>
        <LoadingState />
      </Page>
    );
  }
  if (job.isError) {
    return (
      <Page>
        <ErrorState
          message={t(
            errorCode(job.error) === "job_not_open"
              ? "publicJobs.notOpen"
              : "publicJobs.error",
          )}
        />
        <Link to={CANDIDATE_JOBS_PATH} className={linkClass}>
          {t("jobs.candidate.title")}
        </Link>
      </Page>
    );
  }
  const current = job.data;

  return (
    <Page width="wide">
      <PageHeader
        title={<BidiText>{current.title}</BidiText>}
        documentTitle={current.title}
        meta={
          <>
            <span className="bg-muted text-foreground rounded-full border px-2.5 py-0.5 text-xs font-medium">
              <BidiText>{current.company_name}</BidiText>
            </span>
            <span className="rounded-full border px-2.5 py-0.5 text-xs font-medium">
              {t(`jobs.seniority.${current.seniority}`)}
            </span>
            {current.referral_available && <ReferralAvailableBadge />}
          </>
        }
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <section
          aria-label={t("publicJobs.pending.label")}
          data-actions
          data-testid="pending-approval"
          className="bg-card border-brand/40 flex flex-col gap-3 rounded-lg border p-4 lg:sticky lg:top-20 lg:order-last"
        >
          <p className="text-sm">{t("publicJobs.pending.message")}</p>
          {statusFailed ? (
            <ErrorState
              testId="pending-status-error"
              message={t("publicJobs.pending.statusError")}
              onRetry={() => {
                void record.refetch();
                if (hasRecord) void match.refetch();
              }}
            />
          ) : statusPending || step === null ? (
            <LoadingState />
          ) : (
            <>
              <NextStepLink step={step} jobId={jobId} />
              <MatchItem match={match} notConfirmed={notConfirmed} />
              <Item
                label={t("publicJobs.pending.applyLabel")}
                testId="apply-availability"
              >
                <p className="text-muted-foreground text-sm">
                  {t("publicJobs.pending.applyUnavailable")}
                </p>
              </Item>
              {current.referral_available && (
                <Item
                  label={t("publicJobs.pending.referralLabel")}
                  testId="referral-availability"
                >
                  <p className="text-muted-foreground text-sm">
                    {t("publicJobs.pending.referralUnavailable")}
                  </p>
                </Item>
              )}
            </>
          )}
        </section>
        <div className="flex min-w-0 flex-col gap-6">
          <Panel title={t("jobs.fields.description")}>
            <BidiText block className="max-w-prose whitespace-pre-line">
              {current.description}
            </BidiText>
          </Panel>
          <Panel title={t("jobs.candidate.detailTitle")}>
            <dl className="wide:grid-cols-[minmax(10rem,auto)_1fr] grid gap-x-6 gap-y-3 text-sm">
              <dt className="text-muted-foreground">
                {t("jobs.fields.location")}
              </dt>
              <dd>
                {current.location ? (
                  <BidiText>{current.location}</BidiText>
                ) : null}
                {current.is_remote && ` · ${t("jobs.fields.isRemote")}`}
              </dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.requiredSkills")}
              </dt>
              <dd>
                <BidiText>{current.required_skills.join(", ")}</BidiText>
              </dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.expiryDate")}
              </dt>
              <dd>{formatDate(current.expiry_date, i18n.language)}</dd>
            </dl>
          </Panel>
        </div>
      </div>
    </Page>
  );
}
