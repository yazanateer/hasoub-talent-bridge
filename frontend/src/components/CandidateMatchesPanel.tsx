import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BandBadge } from "@/components/BandBadge";
import { adminJobRankingPath } from "@/lib/matching/paths";
import { useCandidateMatchesAdmin } from "@/lib/matching/useMatching";

/**
 * One candidate's score for every job, on the admin candidate record, each
 * linking to that job's ranking. A guide for the admin, never a decision.
 */
export function CandidateMatchesPanel({ recordId }: { recordId: string }) {
  const { t } = useTranslation();
  const matches = useCandidateMatchesAdmin(recordId);

  return (
    <section
      data-testid="candidate-matches"
      className="flex flex-col gap-2 rounded-lg border p-4"
    >
      <h2 className="font-semibold">{t("matching.candidateMatches.title")}</h2>
      {matches.isPending ? (
        <p role="status">{t("common.loading")}</p>
      ) : matches.isError ? (
        <p role="alert" className="text-destructive text-sm">
          {t("matching.errors.generic")}
        </p>
      ) : matches.data.length === 0 ? (
        <p className="text-muted-foreground text-sm">
          {t("matching.candidateMatches.empty")}
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {matches.data.map((match, index) => (
            <li
              key={match.job?.job_id ?? index}
              className="flex flex-wrap items-center gap-2"
            >
              {match.job ? (
                <Link
                  to={adminJobRankingPath(match.job.job_id)}
                  className="text-primary underline-offset-4 hover:underline"
                >
                  {match.job.title}
                </Link>
              ) : (
                <span>{t("matching.candidateMatches.jobUnknown")}</span>
              )}
              <span>{t("matching.score", { score: match.score })}</span>
              <BandBadge band={match.band} />
              {match.stale && (
                <span className="text-muted-foreground text-sm">
                  {t("matching.ranking.stale")}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
