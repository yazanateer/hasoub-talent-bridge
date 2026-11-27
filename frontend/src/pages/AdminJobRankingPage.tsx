import { Fragment, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { BandBadge } from "@/components/BandBadge";
import { BelowThresholdDialog } from "@/components/BelowThresholdDialog";
import { ExplanationList } from "@/components/ExplanationList";
import { Button } from "@/components/ui/button";
import { adminCandidatePath } from "@/lib/candidates/paths";
import {
  BANDS,
  type Band,
  type MatchAdmin,
  belowThresholdOf,
  isNotFound,
} from "@/lib/matching/matchingApi";
import {
  useJobRanking,
  useRecommend,
  useRecomputeRanking,
  useShortlist,
} from "@/lib/matching/useMatching";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";

type SortOrder = "ranking" | "scoreDesc" | "scoreAsc";
const SORT_ORDERS: readonly SortOrder[] = ["ranking", "scoreDesc", "scoreAsc"];

/** The server order is Band then score; the admin may re-sort by score. */
function sortRows(rows: MatchAdmin[], order: SortOrder): MatchAdmin[] {
  if (order === "ranking") return rows;
  const sign = order === "scoreDesc" ? -1 : 1;
  return [...rows].sort((a, b) => sign * (a.score - b.score));
}

interface PendingConfirmation {
  recordId: string;
  name: string;
  score: number;
  band: Band;
}

export function AdminJobRankingPage() {
  const crumbs = useRouteBreadcrumbs();
  const { t } = useTranslation();
  const { jobId = "" } = useParams();
  const [band, setBand] = useState<Band | null>(null);
  const [order, setOrder] = useState<SortOrder>("ranking");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [pending, setPending] = useState<PendingConfirmation | null>(null);
  const [recommended, setRecommended] = useState<string | null>(null);

  const ranking = useJobRanking(jobId, band);
  const shortlist = useShortlist(jobId);
  const recompute = useRecomputeRanking(jobId);
  const recommend = useRecommend(jobId);

  const shortlisted = new Set(
    (shortlist.data ?? []).map((entry) => entry.record_id),
  );

  async function onRecommend(row: MatchAdmin) {
    setRecommended(null);
    try {
      await recommend.mutateAsync({
        recordId: row.record_id,
        confirmBelowThreshold: false,
      });
      setRecommended(row.full_name);
    } catch (error) {
      const below = belowThresholdOf(error);
      if (below) {
        recommend.reset();
        setPending({
          recordId: row.record_id,
          name: row.full_name,
          score: below.score,
          band: below.band,
        });
      }
    }
  }

  async function onConfirm() {
    if (!pending) return;
    try {
      await recommend.mutateAsync({
        recordId: pending.recordId,
        confirmBelowThreshold: true,
      });
      setRecommended(pending.name);
    } catch {
      // The error is shown below the table.
    } finally {
      setPending(null);
    }
  }

  const rows = ranking.data ? sortRows(ranking.data, order) : [];
  const anyStale = rows.some((row) => row.stale);

  return (
    <Page width="wide">
      <PageHeader
        breadcrumbs={crumbs}
        title={t("matching.ranking.title")}
        description={t("matching.ranking.intro")}
      />

      <div className="flex flex-wrap items-end gap-4">
        <div className="flex flex-col gap-1">
          <label htmlFor="ranking-band" className="font-medium">
            {t("matching.ranking.bandFilter")}
          </label>
          <select
            id="ranking-band"
            value={band ?? ""}
            onChange={(event) =>
              setBand((event.target.value || null) as Band | null)
            }
            className="border-input bg-background rounded-lg border px-3 py-2"
          >
            <option value="">{t("matching.ranking.allBands")}</option>
            {BANDS.map((value) => (
              <option key={value} value={value}>
                {t(`matching.bands.${value}`)}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-col gap-1">
          <label htmlFor="ranking-sort" className="font-medium">
            {t("matching.ranking.sort")}
          </label>
          <select
            id="ranking-sort"
            value={order}
            onChange={(event) => setOrder(event.target.value as SortOrder)}
            className="border-input bg-background rounded-lg border px-3 py-2"
          >
            {SORT_ORDERS.map((value) => (
              <option key={value} value={value}>
                {t(`matching.ranking.sortOrders.${value}`)}
              </option>
            ))}
          </select>
        </div>
        {anyStale && (
          <Button
            variant="outline"
            disabled={recompute.isPending}
            onClick={() => void recompute.mutateAsync().catch(() => undefined)}
          >
            {recompute.isPending
              ? t("matching.ranking.recomputing")
              : t("matching.ranking.recompute")}
          </Button>
        )}
      </div>

      {recompute.isSuccess && (
        <p role="status" className="text-sm">
          {t("matching.ranking.recomputeRequested")}
        </p>
      )}
      {recommended && (
        <p role="status" className="text-sm">
          {t("matching.ranking.recommendDone", { name: recommended })}
        </p>
      )}
      {recommend.isError && (
        <p role="alert" className="text-destructive text-sm">
          {t("matching.errors.generic")}
        </p>
      )}

      {ranking.isPending ? (
        <p role="status">{t("common.loading")}</p>
      ) : ranking.isError ? (
        <p role="alert" className="text-destructive">
          {t(
            isNotFound(ranking.error)
              ? "matching.errors.jobNotFound"
              : "matching.errors.generic",
          )}
        </p>
      ) : rows.length === 0 ? (
        <p className="text-muted-foreground">{t("matching.ranking.empty")}</p>
      ) : (
        <div
          role="region"
          aria-label={t("matching.ranking.title")}
          tabIndex={0}
          className="focus-visible:ring-ring relative w-full overflow-x-auto rounded-md outline-none focus-visible:ring-3"
        >
          <table className="w-full text-start">
            <thead>
              <tr className="border-b">
                <th className="p-2 text-start">
                  {t("candidate.fields.full_name")}
                </th>
                <th className="p-2 text-start">
                  {t("matching.ranking.state")}
                </th>
                <th className="p-2 text-start">
                  {t("matching.ranking.scoreColumn")}
                </th>
                <th className="p-2 text-start">
                  {t("matching.ranking.bandColumn")}
                </th>
                <th className="p-2 text-start">
                  <span className="sr-only">
                    {t("matching.ranking.actions")}
                  </span>
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => {
                const open = expanded === row.record_id;
                const isShortlisted = shortlisted.has(row.record_id);
                return (
                  <Fragment key={row.record_id}>
                    <tr data-testid="ranking-row" className="border-b">
                      <td className="p-2">
                        <Link
                          to={adminCandidatePath(row.record_id)}
                          className="text-primary underline-offset-4 hover:underline"
                        >
                          {row.full_name}
                        </Link>
                      </td>
                      <td className="p-2">
                        {t(`candidate.states.${row.lifecycle_state}`, {
                          defaultValue: row.lifecycle_state,
                        })}
                      </td>
                      <td className="p-2">
                        <span data-testid="ranking-score">{row.score}</span>
                        {row.stale && (
                          <span className="text-muted-foreground ms-2 text-sm">
                            {t("matching.ranking.stale")}
                          </span>
                        )}
                      </td>
                      <td className="p-2">
                        <BandBadge band={row.band} />
                      </td>
                      <td className="p-2">
                        <div className="flex flex-wrap gap-2">
                          <Button
                            variant="ghost"
                            size="sm"
                            aria-expanded={open}
                            onClick={() =>
                              setExpanded(open ? null : row.record_id)
                            }
                          >
                            {open
                              ? t("matching.ranking.hideDetails")
                              : t("matching.ranking.showDetails")}
                          </Button>
                          {isShortlisted ? (
                            <span className="text-sm">
                              {t("matching.ranking.recommended")}
                            </span>
                          ) : (
                            <Button
                              size="sm"
                              disabled={recommend.isPending}
                              onClick={() => void onRecommend(row)}
                            >
                              {t("matching.ranking.recommend")}
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                    {open && (
                      <tr className="border-b">
                        <td colSpan={5} className="p-2">
                          <ExplanationList explanation={row.explanation} />
                        </td>
                      </tr>
                    )}
                  </Fragment>
                );
              })}
            </tbody>
          </table>
        </div>
      )}

      {pending && (
        <BelowThresholdDialog
          candidateName={pending.name}
          score={pending.score}
          band={pending.band}
          busy={recommend.isPending}
          onConfirm={() => void onConfirm()}
          onCancel={() => setPending(null)}
        />
      )}
    </Page>
  );
}

export default AdminJobRankingPage;
