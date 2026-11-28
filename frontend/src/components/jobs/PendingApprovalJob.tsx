import { isAxiosError } from "axios";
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
  CANDIDATE_PROFILE_PATH,
  CANDIDATE_REGISTER_PATH,
} from "@/lib/candidates/paths";
import { useCandidateRecord } from "@/lib/candidates/useCandidate";
import { errorCode } from "@/lib/jobs/errors";
import { CANDIDATE_JOBS_PATH, candidateJobPath } from "@/lib/jobs/paths";
import { usePublicJob } from "@/lib/jobs/usePublicJobs";
import { isNotConfirmed } from "@/lib/matching/matchingApi";
import { useOwnMatch } from "@/lib/matching/useMatching";
import { CANDIDATE_SCHEDULING_PATH } from "@/lib/scheduling/paths";

const linkClass = "text-brand font-medium underline-offset-4 hover:underline";

function NextStep({
  jobId,
  notConfirmed,
}: {
  jobId: string;
  notConfirmed: boolean;
}) {
  const { t } = useTranslation();
  const record = useCandidateRecord();
  if (record.isPending) return null;
  if (record.isSuccess && record.data === null) {
    return (
      <Link
        to={CANDIDATE_REGISTER_PATH}
        className={linkClass}
        onClick={() =>
          rememberReturnLocation(candidateJobPath(jobId), { force: true })
        }
      >
        {t("publicJobs.pending.register")}
      </Link>
    );
  }
  if (notConfirmed) {
    return (
      <Link to={CANDIDATE_CV_PATH} className={linkClass}>
        {t("publicJobs.pending.uploadCv")}
      </Link>
    );
  }
  if (record.data?.lifecycle_state === "One_on_One_Scheduled") {
    return (
      <Link to={CANDIDATE_SCHEDULING_PATH} className={linkClass}>
        {t("publicJobs.pending.scheduling")}
      </Link>
    );
  }
  return (
    <Link to={CANDIDATE_PROFILE_PATH} className={linkClass}>
      {t("publicJobs.pending.profile")}
    </Link>
  );
}

function OwnBand({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const match = useOwnMatch(jobId);
  if (match.isPending) return null;
  if (match.isError) {
    // No score for this job yet is not a failure; anything else is shown as such.
    if (isAxiosError(match.error) && match.error.response?.status === 404) {
      return null;
    }
    return (
      <p
        className="text-muted-foreground text-sm"
        data-testid="match-unavailable"
      >
        {t("publicJobs.pending.matchUnavailable")}
      </p>
    );
  }
  if (isNotConfirmed(match.data)) return null;
  return (
    <div className="flex flex-col gap-1" data-testid="own-band">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span>{t("publicJobs.pending.yourMatch")}</span>
        <BandBadge band={match.data.band} />
      </div>
      <p className="text-muted-foreground text-xs">
        {t("publicJobs.pending.bandIsGuide")}
      </p>
    </div>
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
  const match = useOwnMatch(jobId);
  const notConfirmed = match.isSuccess && isNotConfirmed(match.data);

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
          <NextStep jobId={jobId} notConfirmed={notConfirmed} />
          {notConfirmed ? (
            <p className="text-muted-foreground text-sm">
              {t("publicJobs.pending.noCvYet")}
            </p>
          ) : (
            <OwnBand jobId={jobId} />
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
