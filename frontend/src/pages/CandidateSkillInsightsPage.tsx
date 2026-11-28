import { Info } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { InsightsFreshness } from "@/components/insights/InsightsFreshness";
import { SkillGapList } from "@/components/insights/SkillGapList";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { CANDIDATE_CV_PATH } from "@/lib/candidates/paths";
import { isNotApproved } from "@/lib/insights/insightsApi";
import { useOwnInsights } from "@/lib/insights/useInsights";
import { isNotConfirmed } from "@/lib/matching/matchingApi";

/**
 * Skill_Insights: the skills the open jobs ask for that the Candidate's
 * confirmed profile does not show (skill-gap-insights 1, 2, 3, 5).
 *
 * Coaching only: nothing here warns about or blocks an application (2.6), every
 * estimate is a change of band (2.5), and a skill is to be added only after real
 * experience with it (3.2).
 */
export function CandidateSkillInsightsPage() {
  const { t } = useTranslation();
  const insights = useOwnInsights();

  return (
    <Page>
      <PageHeader
        title={t("insights.candidate.title")}
        description={t("insights.candidate.intro")}
      />
      {insights.isPending ? (
        <LoadingState />
      ) : insights.isError ? (
        <ErrorState
          message={t("matching.errors.generic")}
          onRetry={() => void insights.refetch()}
        />
      ) : isNotConfirmed(insights.data) ? (
        <section
          data-testid="cv-not-confirmed"
          className="bg-card flex flex-col items-start gap-2 rounded-lg border p-4"
        >
          <p>{t("insights.candidate.notConfirmed")}</p>
          <Link
            to={CANDIDATE_CV_PATH}
            className="text-brand focus-visible:ring-ring/50 rounded-sm font-medium underline-offset-4 hover:underline focus-visible:ring-3 focus-visible:outline-none"
          >
            {t("insights.candidate.reviewCv")}
          </Link>
        </section>
      ) : isNotApproved(insights.data) ? (
        <section
          data-testid="not-approved"
          className="bg-card rounded-lg border p-4"
        >
          <p>{t("insights.candidate.notApproved")}</p>
        </section>
      ) : (
        <>
          <InsightsFreshness
            scope="candidate"
            basedOn={t("insights.candidate.basedOn", {
              count: insights.data.open_jobs,
            })}
            computedAt={insights.data.computed_at}
            updating={insights.data.updating}
          />
          {insights.data.skills.length === 0 ? (
            <EmptyState
              testId="skill-gaps-empty"
              title={t("insights.candidate.empty")}
            />
          ) : (
            <>
              <div
                role="note"
                data-testid="insights-note"
                className="bg-muted flex gap-3 rounded-lg border p-4 text-sm"
              >
                <Info
                  aria-hidden="true"
                  className="text-muted-foreground mt-0.5 size-4 shrink-0"
                />
                <div className="flex flex-col gap-1">
                  <p className="font-medium">
                    {t("insights.candidate.honesty")}
                  </p>
                  <p>{t("insights.candidate.estimateNote")}</p>
                  <p>{t("insights.candidate.applyAnyJob")}</p>
                </div>
              </div>
              <SkillGapList skills={insights.data.skills} />
            </>
          )}
        </>
      )}
    </Page>
  );
}

export default CandidateSkillInsightsPage;
