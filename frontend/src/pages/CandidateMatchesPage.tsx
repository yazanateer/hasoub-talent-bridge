import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";

import { BandBadge } from "@/components/BandBadge";
import { ExplanationList } from "@/components/ExplanationList";
import { GuidanceList } from "@/components/GuidanceList";
import { Button } from "@/components/ui/button";
import { clearIntent } from "@/lib/auth/returnIntent";
import { CANDIDATE_CV_PATH } from "@/lib/candidates/paths";
import {
  type MatchSelf,
  isNotConfirmed,
  isNotFound,
} from "@/lib/matching/matchingApi";
import { useOwnGuidance, useOwnMatches } from "@/lib/matching/useMatching";
import { useCvDocument } from "@/lib/cv/useCv";

/** Matches are prepared in the background; after this long an empty list is final. */
export const PREPARING_WINDOW_MS = 10 * 60 * 1000;

/** True while `confirmedAt` is less than the window ago; flips to false by itself. */
function useWithinPreparingWindow(confirmedAt: string | null | undefined) {
  const [now, setNow] = useState(() => Date.now());
  const start = confirmedAt ? Date.parse(confirmedAt) : Number.NaN;
  const remaining = Number.isNaN(start) ? 0 : start + PREPARING_WINDOW_MS - now;
  useEffect(() => {
    if (remaining <= 0) return;
    const id = setTimeout(() => setNow(Date.now()), remaining + 1);
    return () => clearTimeout(id);
  }, [remaining]);
  return remaining > 0;
}

function errorKey(error: unknown): string {
  return isNotFound(error)
    ? "matching.errors.notAvailable"
    : "matching.errors.generic";
}

/** CV_Guidance, general (jobId null) or for one job. */
function GuidancePanel({ jobId }: { jobId: string | null }) {
  const { t } = useTranslation();
  const guidance = useOwnGuidance(jobId);
  if (guidance.isPending) {
    return <p role="status">{t("common.loading")}</p>;
  }
  if (guidance.isError) {
    return (
      <p role="alert" className="text-destructive">
        {t(errorKey(guidance.error))}
      </p>
    );
  }
  if (isNotConfirmed(guidance.data)) return null;
  return <GuidanceList guidance={guidance.data} />;
}

const WORK_MODES = ["remote", "hybrid", "onsite"] as const;

/** The work mode in the interface language; a value we do not know is shown as it came. */
function workModeLabel(
  value: string | null,
  t: (key: string) => string,
): string | null {
  if (!value) return null;
  return (WORK_MODES as readonly string[]).includes(value)
    ? t(`matching.candidate.workMode.${value}`)
    : value;
}

function MatchCard({ match }: { match: MatchSelf }) {
  const { t } = useTranslation();
  const [showExplanation, setShowExplanation] = useState(false);
  const [showGuidance, setShowGuidance] = useState(false);
  const { job } = match;
  const where = [job.location, workModeLabel(job.remote, t)]
    .filter(Boolean)
    .join(" · ");
  const explanationId = `explanation-${job.job_id}`;
  const guidanceId = `guidance-${job.job_id}`;

  return (
    <li
      data-testid="match-card"
      className="bg-card flex flex-col gap-3 rounded-lg border p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex flex-col">
          <h3 className="font-semibold">{job.title}</h3>
          <p className="text-muted-foreground text-sm">
            {where ? `${job.company_name} · ${where}` : job.company_name}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <span data-testid="match-score" className="font-medium">
            {t("matching.score", { score: match.score })}
          </span>
          <BandBadge band={match.band} />
        </div>
      </div>
      <p className="text-muted-foreground text-xs" data-testid="band-guide">
        {t("matching.bandGuide")}
      </p>
      {match.stale && (
        <p className="text-muted-foreground text-sm">
          {t("matching.candidate.updating")}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          variant="outline"
          aria-expanded={showExplanation}
          aria-controls={explanationId}
          onClick={() => setShowExplanation((open) => !open)}
        >
          {showExplanation
            ? t("matching.candidate.hideExplanation")
            : t("matching.candidate.showExplanation")}
        </Button>
        <Button
          variant="outline"
          aria-expanded={showGuidance}
          aria-controls={guidanceId}
          onClick={() => setShowGuidance((open) => !open)}
        >
          {showGuidance
            ? t("matching.candidate.hideJobGuidance")
            : t("matching.candidate.showJobGuidance")}
        </Button>
      </div>
      {showExplanation && (
        <div id={explanationId}>
          <ExplanationList explanation={match.explanation} />
        </div>
      )}
      {showGuidance && (
        <section id={guidanceId} className="flex flex-col gap-2">
          <h4 className="font-medium">
            {t("matching.guidance.jobTitle", { title: job.title })}
          </h4>
          <GuidancePanel jobId={job.job_id} />
        </section>
      )}
    </li>
  );
}

/**
 * The candidate's own Suitability_Score per open job, with explanations and CV
 * guidance. Scores are a coaching aid: nothing here warns about or blocks an
 * application because of a score.
 */
export function CandidateMatchesPage() {
  const { t } = useTranslation();
  const cv = useCvDocument();
  const currentVersion = cv.data?.versions.find((v) => v.is_current);
  const withinWindow = useWithinPreparingWindow(currentVersion?.confirmed_at);
  const matches = useOwnMatches(withinWindow);
  // The Intent has been used once this page displays (3.4).
  useEffect(() => {
    clearIntent();
  }, []);

  return (
    <Page>
      <PageHeader
        title={t("matching.candidate.title")}
        description={t("matching.candidate.intro")}
      />
      {matches.isPending ||
      (matches.isError && matches.isFetching) ||
      (!matches.isError &&
        Array.isArray(matches.data) &&
        matches.data.length === 0 &&
        cv.isPending) ? (
        <LoadingState />
      ) : matches.isError ? (
        <ErrorState
          testId="matches-error"
          message={t(
            isNotFound(matches.error)
              ? "matching.errors.notAvailable"
              : "matching.errors.unavailable",
          )}
          onRetry={() => void matches.refetch()}
        />
      ) : isNotConfirmed(matches.data) ? (
        <section
          data-testid="cv-not-confirmed"
          className="bg-card flex flex-col items-start gap-2 rounded-lg border p-4"
        >
          <p>{t("matching.candidate.notConfirmed")}</p>
          <Link
            to={CANDIDATE_CV_PATH}
            className="text-brand inline-flex min-h-11 items-center font-medium underline-offset-4 hover:underline"
          >
            {t("matching.candidate.reviewCv")}
          </Link>
        </section>
      ) : (
        <>
          <section className="flex flex-col gap-3">
            <h2 className="text-lg font-semibold">
              {t("matching.candidate.jobsTitle")}
            </h2>
            {matches.data.length === 0 && withinWindow ? (
              <p
                role="status"
                data-testid="matches-preparing"
                className="text-muted-foreground"
              >
                {t("matching.candidate.preparing")}
              </p>
            ) : matches.data.length === 0 ? (
              <p className="text-muted-foreground">
                {t("matching.candidate.empty")}
              </p>
            ) : (
              <ul className="flex flex-col gap-3">
                {matches.data.map((match) => (
                  <MatchCard key={match.job.job_id} match={match} />
                ))}
              </ul>
            )}
          </section>
          <section className="bg-card wide:p-6 flex flex-col gap-2 rounded-lg border p-4">
            <h2 className="text-lg font-semibold">
              {t("matching.guidance.title")}
            </h2>
            <GuidancePanel jobId={null} />
          </section>
        </>
      )}
    </Page>
  );
}

export default CandidateMatchesPage;
