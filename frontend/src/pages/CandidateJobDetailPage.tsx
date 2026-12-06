import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { ExternalLink } from "lucide-react";
import { Link, useParams } from "react-router";

import { ApplicationStatusActions } from "@/components/applications/ApplicationStatusActions";
import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";
import { ApplyButton } from "@/components/applications/ApplyButton";
import { BidiText } from "@/components/BidiText";
import { formatDate } from "@/components/jobs/format";
import { ReferralAvailableBadge } from "@/components/jobs/ReferralAvailableBadge";
import { applicationErrorKey } from "@/lib/applications/errors";
import { CANDIDATE_APPLICATIONS_PATH } from "@/lib/applications/paths";
import { useApplicationForJob } from "@/lib/applications/useCandidateApplications";
import { PendingApprovalJob } from "@/components/jobs/PendingApprovalJob";
import { browsingErrorKey, errorCode } from "@/lib/jobs/errors";
import { clearIntent, peekIntent } from "@/lib/auth/returnIntent";
import { CANDIDATE_JOBS_PATH, candidateJobPath } from "@/lib/jobs/paths";
import { useCandidateJob } from "@/lib/jobs/useCandidateJobs";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { ReferralStatusBadge } from "@/components/referrals/ReferralStatusBadge";
import { RequestReferralControl } from "@/components/referrals/RequestReferralControl";
import { useCandidateRecord } from "@/lib/candidates/useCandidate";
import { referralErrorKey } from "@/lib/referrals/errors";
import { candidateReferralPath } from "@/lib/referrals/paths";
import { useReferralRequestForJob } from "@/lib/referrals/useCandidateReferralRequests";

/**
 * One open job. Shows the "Referral available" marker and nothing about the
 * Referrer. The application link is shown as text.
 *
 * Applying (applications-external-flow): with no application for the job the
 * page offers Apply, which records Interested and opens the company's site in a
 * new tab; with one it shows the application's status and the stage actions
 * instead. When the job request fails (browsing not available, or the job is no
 * longer open) the error state is shown and there is no Apply control. A
 * Candidate HL has not approved yet sees the job's public fields, the next step
 * and their own band instead (public-job-board 3.6, 3.9). No score or band is
 * shown to an approved Candidate here, and none gates applying.
 *
 * Referral requests (referral-requests 12.1, 12.5): on a Referral_Job (this page
 * only ever shows open jobs) an Approved_Active Candidate with no request sees
 * "Request referral"; with a request, its status label instead ("With HL" for
 * ``Requested``). Nothing about the Referrer is shown.
 */
export function CandidateJobDetailPage() {
  const { t, i18n } = useTranslation();
  const { jobId } = useParams();
  const job = useCandidateJob(jobId);
  // Asked only once the job itself is readable: no job, no Apply control.
  const application = useApplicationForJob(job.isSuccess ? jobId : undefined);
  const referralJob = job.isSuccess && job.data.referral_available;
  const referral = useReferralRequestForJob(referralJob ? jobId : undefined);
  const record = useCandidateRecord({ enabled: referralJob });
  const crumbs = useRouteBreadcrumbs();

  // A Visitor who chose "Request referral" before signing in (public-job-board-
  // cv-match 8.1, 8.2): read once per job, then focus the trigger. The dialog
  // is never opened and no request is made here.
  const jobPath = jobId ? candidateJobPath(jobId) : null;
  const [heldFor] = useState(() =>
    jobPath && peekIntent(jobPath) === "request_referral" ? jobPath : null,
  );
  const intentHeld = heldFor !== null && heldFor === jobPath;
  const referralRef = useRef<HTMLDivElement>(null);
  const eligible = record.data?.lifecycle_state === "Approved_Active";
  useEffect(() => {
    if (!intentHeld) return;
    if (job.isError) {
      const code = errorCode(job.error);
      if (code === "job_not_open" || code === "browsing_not_available") {
        clearIntent();
      }
      return;
    }
    if (!job.isSuccess) return;
    if (!job.data.referral_available) {
      clearIntent();
      return;
    }
    if (referral.isPending || record.isPending) return;
    if (referral.isError || record.isError) return;
    if (referral.data || !eligible) {
      clearIntent();
      return;
    }
    const section = referralRef.current;
    const trigger = section?.querySelector<HTMLElement>(
      '[data-testid="request-referral"]',
    );
    if (section && trigger) {
      section.scrollIntoView?.({ block: "center" });
      trigger.focus();
      clearIntent();
    }
  }, [intentHeld, job, referral, record, eligible]);

  if (job.isPending) {
    return (
      <Page>
        <LoadingState />
      </Page>
    );
  }
  if (
    job.isError &&
    jobId &&
    errorCode(job.error) === "browsing_not_available"
  ) {
    // Not approved yet: the job's public fields, the next step and the own band,
    // never an Apply control (public-job-board 3.6, 3.9, 3.10).
    return <PendingApprovalJob jobId={jobId} />;
  }
  if (job.isError && errorCode(job.error) === "job_not_open") {
    return (
      <Page>
        <ErrorState message={t("referrals.jobPage.closed")} />
        <Link
          to={CANDIDATE_JOBS_PATH}
          className="text-brand font-medium underline-offset-4 hover:underline"
        >
          {t("jobs.candidate.title")}
        </Link>
      </Page>
    );
  }
  if (job.isError) {
    return (
      <Page>
        <ErrorState
          message={t(browsingErrorKey(job.error))}
          onRetry={() => void job.refetch()}
        />
        <Link
          to={CANDIDATE_JOBS_PATH}
          className="text-brand font-medium underline-offset-4 hover:underline"
        >
          {t("jobs.candidate.title")}
        </Link>
      </Page>
    );
  }
  const current = job.data;

  return (
    <Page width="wide">
      <PageHeader
        breadcrumbs={crumbs}
        title={<BidiText>{current.title}</BidiText>}
        documentTitle={current.title}
        meta={
          <>
            <span className="bg-muted text-foreground rounded-full border px-2.5 py-0.5 text-xs font-medium">
              <BidiText>{current.company_name}</BidiText>
            </span>
            <span className="rounded-full border px-2.5 py-0.5 text-xs font-medium">
              {t(`jobs.employmentType.${current.employment_type}`)}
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
          aria-label={t("applications.statusLabel")}
          data-actions
          className="bg-card border-brand/40 flex flex-col gap-3 rounded-lg border p-4 lg:sticky lg:top-20 lg:order-last"
        >
          {application.isPending ? (
            <p role="status" className="text-sm">
              {t("common.loading")}
            </p>
          ) : application.isError ? (
            <p role="alert" className="text-destructive text-sm">
              {t(applicationErrorKey(application.error))}
            </p>
          ) : (
            <>
              {application.data && (
                <>
                  <ApplicationStatusBadge status={application.data.status} />
                  <ApplicationStatusActions application={application.data} />
                </>
              )}
              <ApplyButton
                jobId={current.id}
                applied={application.data !== null}
              />
            </>
          )}
          <Link
            to={CANDIDATE_APPLICATIONS_PATH}
            className="text-brand text-sm font-medium underline-offset-4 hover:underline"
          >
            {t("applications.title")}
          </Link>
          {current.referral_available && (
            <div
              ref={referralRef}
              data-testid="referral-section"
              className="flex flex-col items-start gap-2 border-t pt-3"
            >
              <h2 className="text-sm font-semibold">
                {t("referrals.statusLabel")}
              </h2>
              {referral.isPending || record.isPending ? (
                <p role="status" className="text-sm">
                  {t("common.loading")}
                </p>
              ) : referral.isError ? (
                <ErrorState
                  message={t(referralErrorKey(referral.error))}
                  onRetry={() => void referral.refetch()}
                />
              ) : record.isError ? (
                <ErrorState
                  message={t("referrals.jobPage.statusUnavailable")}
                  onRetry={() => void record.refetch()}
                />
              ) : referral.data ? (
                <>
                  <ReferralStatusBadge
                    status={referral.data.status}
                    audience="candidate"
                  />
                  <Link
                    to={candidateReferralPath(referral.data.id)}
                    className="text-brand text-sm font-medium underline-offset-4 hover:underline"
                  >
                    {t("referrals.list.open")}
                  </Link>
                </>
              ) : record.data?.lifecycle_state === "Approved_Active" ? (
                <RequestReferralControl jobId={current.id} />
              ) : null}
            </div>
          )}
          {intentHeld && !current.referral_available && (
            <p
              role="status"
              data-testid="referral-not-offered"
              className="border-t pt-3 text-sm"
            >
              {t("referrals.jobPage.notReferral")}
            </p>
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
                {t("jobs.fields.companyName")}
              </dt>
              <dd>
                <BidiText>{current.company_name}</BidiText>
              </dd>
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
                {t("jobs.fields.employmentType")}
              </dt>
              <dd>{t(`jobs.employmentType.${current.employment_type}`)}</dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.seniority")}
              </dt>
              <dd>{t(`jobs.seniority.${current.seniority}`)}</dd>
              {current.salary && (
                <>
                  <dt className="text-muted-foreground">
                    {t("jobs.fields.salaryMin")}
                  </dt>
                  <dd dir="ltr" className="text-start">
                    {current.salary.currency}{" "}
                    {new Intl.NumberFormat(i18n.language).format(
                      current.salary.minimum,
                    )}
                  </dd>
                  <dt className="text-muted-foreground">
                    {t("jobs.fields.salaryMax")}
                  </dt>
                  <dd dir="ltr" className="text-start">
                    {current.salary.currency}{" "}
                    {new Intl.NumberFormat(i18n.language).format(
                      current.salary.maximum,
                    )}
                  </dd>
                </>
              )}
              <dt className="text-muted-foreground">
                {t("jobs.fields.requiredSkills")}
              </dt>
              <dd>
                <BidiText>{current.required_skills.join(", ")}</BidiText>
              </dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.nice_to_have_skills")}
              </dt>
              <dd>
                <BidiText>{current.nice_to_have_skills.join(", ")}</BidiText>
              </dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.expiryDate")}
              </dt>
              <dd>{formatDate(current.expiry_date, i18n.language)}</dd>
              <dt className="text-muted-foreground">
                {t("jobs.fields.applicationLink")}
              </dt>
              <dd
                dir="ltr"
                className="flex items-start gap-1 text-start break-all"
              >
                <ExternalLink
                  aria-hidden="true"
                  className="text-muted-foreground mt-0.5 size-3.5 shrink-0"
                />
                {current.application_link}
              </dd>
            </dl>
          </Panel>
        </div>
      </div>
    </Page>
  );
}

export default CandidateJobDetailPage;
