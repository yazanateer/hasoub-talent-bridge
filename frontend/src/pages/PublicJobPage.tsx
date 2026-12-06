import { useTranslation } from "react-i18next";
import { Link, Navigate, useNavigate, useParams } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDate } from "@/components/jobs/format";
import { MatchMyCvCta } from "@/components/jobs/MatchMyCvCta";
import { ReferralAvailableBadge } from "@/components/jobs/ReferralAvailableBadge";
import { RequestReferralCta } from "@/components/jobs/RequestReferralCta";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { Button } from "@/components/ui/button";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { REGISTER_PATH } from "@/lib/auth/paths";
import { rememberReturnLocation } from "@/lib/auth/returnLocation";
import { useSession } from "@/lib/auth/useSession";
import { errorCode } from "@/lib/jobs/errors";
import { candidateJobPath } from "@/lib/jobs/paths";
import { usePublicJob } from "@/lib/jobs/usePublicJobs";
import { landingPath } from "@/lib/routes/access";
import { HOME_PATH } from "@/lib/routes/routes";

/**
 * One open job for a Visitor (public-job-board 2, 3.1, 3.2). Shows the
 * Public_Job_Fields and two actions; each keeps the job as the place to come
 * back to after registering or signing in. No application link is shown (2.3).
 * A signed-in Candidate is sent to the candidate job page; another Role to its
 * home (3.7).
 */
export function PublicJobPage() {
  const { t, i18n } = useTranslation();
  const { jobId } = useParams();
  const navigate = useNavigate();
  const { session, isLoading } = useSession();
  // Asked only for a Visitor: a signed-in user is sent elsewhere (3.7).
  const job = usePublicJob(isLoading || session ? undefined : jobId);

  if (isLoading) return <LoadingState />;
  if (session) {
    return (
      <Navigate
        to={
          session.role === "Candidate" && jobId
            ? candidateJobPath(jobId)
            : landingPath(session.role)
        }
        replace
      />
    );
  }

  const go = (to: string) => {
    if (jobId) rememberReturnLocation(candidateJobPath(jobId), { force: true });
    void navigate(to);
  };
  const backLink = (
    <Link
      to={HOME_PATH}
      className="text-brand inline-flex min-h-11 items-center font-medium underline-offset-4 hover:underline"
    >
      {t("publicJobs.back")}
    </Link>
  );

  if (job.isPending) {
    return (
      <Page>
        <LoadingState />
      </Page>
    );
  }
  if (job.isError) {
    const closed = errorCode(job.error) === "job_not_open";
    return (
      <Page>
        <PageHeader
          title={t(closed ? "publicJobs.notOpenTitle" : "publicJobs.error")}
        />
        {closed ? (
          <p data-testid="job-not-open">{t("publicJobs.notOpen")}</p>
        ) : (
          <ErrorState
            message={t("publicJobs.error")}
            onRetry={() => void job.refetch()}
          />
        )}
        {backLink}
      </Page>
    );
  }
  const current = job.data;

  return (
    <Page width="wide">
      {backLink}
      <PageHeader
        title={<BidiText>{current.title}</BidiText>}
        documentTitle={`${current.title} · ${current.company_name}`}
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
          aria-label={t("publicJobs.actionsLabel")}
          data-actions
          className="bg-card border-brand/40 flex flex-col gap-3 rounded-lg border p-4 lg:sticky lg:top-20 lg:order-last"
        >
          <Button
            variant="brand"
            size="lg"
            className="min-h-11"
            onClick={() => go(REGISTER_PATH)}
          >
            {t("publicJobs.registerToApply")}
          </Button>
          <Button
            variant="outline"
            size="lg"
            className="min-h-11"
            onClick={() => go(SIGN_IN_PATH)}
          >
            {t("publicJobs.haveAccount")}
          </Button>
          <p className="text-muted-foreground text-sm">
            {t("publicJobs.howApplying")}
          </p>
          <MatchMyCvCta />
          <RequestReferralCta
            jobId={current.id}
            referralAvailable={current.referral_available}
          />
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

export default PublicJobPage;
