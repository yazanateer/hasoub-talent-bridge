import { ArrowRight } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate } from "react-router";

import { BrandBand } from "@/components/layout/BrandBand";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { Panel } from "@/components/patterns/Panel";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { StatusBadge } from "@/components/patterns/StatusBadge";
import { buttonVariants } from "@/components/ui/button";
import type { LifecycleState } from "@/lib/candidates/candidatesApi";
import {
  CANDIDATE_CV_PATH,
  CANDIDATE_FILE_PATH,
  CANDIDATE_PROFILE_PATH,
  CANDIDATE_REGISTER_PATH,
} from "@/lib/candidates/paths";
import { useCandidateRecord } from "@/lib/candidates/useCandidate";
import { CANDIDATE_JOBS_PATH, REFERRER_JOBS_PATH } from "@/lib/jobs/paths";
import type { ApprovalState } from "@/lib/referrers/referrersApi";
import { REFERRER_PROFILE_PATH } from "@/lib/referrers/paths";
import { useReferrerProfile } from "@/lib/referrers/useReferrerProfile";
import { useSession } from "@/lib/auth/useSession";
import { ADMIN_HOME_PATH } from "@/lib/routes/routes";
import { CANDIDATE_SCHEDULING_PATH } from "@/lib/scheduling/paths";

const CANDIDATE_NEXT: Record<LifecycleState, string> = {
  Registered: CANDIDATE_PROFILE_PATH,
  Under_Review: CANDIDATE_CV_PATH,
  One_on_One_Scheduled: CANDIDATE_SCHEDULING_PATH,
  Approved_Active: CANDIDATE_JOBS_PATH,
  Placed: CANDIDATE_FILE_PATH,
  Declined: CANDIDATE_PROFILE_PATH,
};

const REFERRER_NEXT: Record<ApprovalState | "none", string> = {
  none: REFERRER_PROFILE_PATH,
  Pending_Approval: REFERRER_PROFILE_PATH,
  Approved: REFERRER_JOBS_PATH,
  Declined: REFERRER_PROFILE_PATH,
};

/**
 * The Candidate and Referrer landing page (`/home`, design 3.7): the current
 * state as a badge and one plain-language next step. HL_Admin goes to the
 * admin home; a Candidate without a record goes to registration (4.10).
 */
export function RoleHomePage() {
  const { session } = useSession();
  if (!session) return null;
  if (session.role === "HL_Admin")
    return <Navigate to={ADMIN_HOME_PATH} replace />;
  return session.role === "Candidate" ? (
    <CandidateStatus email={session.email} />
  ) : (
    <ReferrerStatus email={session.email} />
  );
}

/**
 * The page frame. The Brand_Band sits above it in the main view only, not
 * while the status loads or fails (brand-theme design, BrandBand).
 */
function HomeFrame({
  email,
  band,
  children,
}: {
  email: string;
  band: boolean;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <>
      {band && <BrandBand />}
      <Page>
        <PageHeader
          title={t("home.title")}
          description={t("home.welcome", {
            email: `⁨${email}⁩`,
          })}
        />
        {children}
      </Page>
    </>
  );
}

function NextStep({
  text,
  to,
  action,
}: {
  text: string;
  to: string;
  action: string;
}) {
  const { t } = useTranslation();
  return (
    <div data-actions className="flex flex-col gap-3">
      <h3 className="text-sm font-semibold">{t("home.nextTitle")}</h3>
      <p className="max-w-prose">{text}</p>
      <Link
        to={to}
        className={buttonVariants({
          variant: "brand",
          size: "lg",
          className: "w-fit",
        })}
      >
        {action}
        <ArrowRight
          aria-hidden="true"
          data-icon="inline-end"
          className="rtl:-scale-x-100"
        />
      </Link>
    </div>
  );
}

function CandidateStatus({ email }: { email: string }) {
  const { t } = useTranslation();
  const record = useCandidateRecord();
  if (record.isPending)
    return (
      <HomeFrame email={email} band={false}>
        <LoadingState />
      </HomeFrame>
    );
  if (record.isError) {
    return (
      <HomeFrame email={email} band={false}>
        <ErrorState
          message={t("home.error")}
          onRetry={() => void record.refetch()}
        />
      </HomeFrame>
    );
  }
  if (!record.data) return <Navigate to={CANDIDATE_REGISTER_PATH} replace />;
  const state = record.data.lifecycle_state;
  return (
    <HomeFrame email={email} band>
      <Panel title={t("home.statusTitle")}>
        <StatusBadge kind="lifecycle" value={state} testId="home-status" />
        <NextStep
          text={t(`home.candidate.${state}`)}
          to={CANDIDATE_NEXT[state]}
          action={t(`home.candidate.action.${state}`)}
        />
      </Panel>
    </HomeFrame>
  );
}

function ReferrerStatus({ email }: { email: string }) {
  const { t } = useTranslation();
  const profile = useReferrerProfile();
  if (profile.isPending)
    return (
      <HomeFrame email={email} band={false}>
        <LoadingState />
      </HomeFrame>
    );
  if (profile.isError) {
    return (
      <HomeFrame email={email} band={false}>
        <ErrorState
          message={t("home.error")}
          onRetry={() => void profile.refetch()}
        />
      </HomeFrame>
    );
  }
  const state = profile.data?.approval_state ?? "none";
  return (
    <HomeFrame email={email} band>
      <Panel title={t("home.statusTitle")}>
        {state === "none" ? (
          <p
            data-testid="home-status"
            className="text-muted-foreground text-sm"
          >
            {t("home.referrer.noProfile")}
          </p>
        ) : (
          <StatusBadge kind="referrer" value={state} testId="home-status" />
        )}
        <NextStep
          text={t(`home.referrer.${state}`)}
          to={REFERRER_NEXT[state]}
          action={t(`home.referrer.action.${state}`)}
        />
      </Panel>
    </HomeFrame>
  );
}

export default RoleHomePage;
