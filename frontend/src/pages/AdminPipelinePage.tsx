import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { DataTable } from "@/components/patterns/DataTable";
import {
  FIELD_CONTROL_CLASS,
  FilterToolbar,
} from "@/components/patterns/FilterToolbar";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { StatusBadge } from "@/components/patterns/StatusBadge";
import { Button } from "@/components/ui/button";
import {
  LIFECYCLE_STATES,
  type LifecycleState,
} from "@/lib/candidates/candidatesApi";
import { adminCandidatePath } from "@/lib/candidates/paths";
import { formatDay } from "@/lib/dashboard/businessDay";
import type { PipelineItem } from "@/lib/dashboard/types";
import {
  usePipelineCounts,
  usePipelinePage,
} from "@/lib/dashboard/useDashboard";
import { useDebouncedValue } from "@/lib/useDebouncedValue";

const PIPELINE_VIEW_KEY = "hasoub.admin.pipeline.view";
type View = "board" | "table";

function readView(): View {
  try {
    return window.localStorage.getItem(PIPELINE_VIEW_KEY) === "table"
      ? "table"
      : "board";
  } catch {
    return "board";
  }
}

const linkClass = "font-medium underline-offset-4 hover:underline";

/**
 * Pipeline_View (admin-dashboard-and-analytics 4): every candidate by state as
 * a board or a table, counts over the whole pipeline, name search and "show
 * declined". Rows link to the candidate file; nothing here changes a state (4.8).
 */
export function AdminPipelinePage() {
  const { t, i18n } = useTranslation();
  const [view, setView] = useState<View>(readView);
  const [state, setState] = useState<LifecycleState | "">("");
  const [search, setSearch] = useState("");
  const [includeDeclined, setIncludeDeclined] = useState(false);
  const q = useDebouncedValue(search.trim(), 300);
  const filters = {
    ...(state ? { state } : {}),
    ...(q ? { q } : {}),
    include_declined: includeDeclined,
  };
  const counts = usePipelineCounts(filters);
  const pages = usePipelinePage(filters);
  const items = pages.data?.pages.flatMap((page) => page.items) ?? [];
  const states = LIFECYCLE_STATES.filter(
    (value) => includeDeclined || value !== "Declined",
  );

  const choose = (next: View) => {
    setView(next);
    try {
      window.localStorage.setItem(PIPELINE_VIEW_KEY, next);
    } catch {
      // Storage unavailable: the choice lasts for this visit only.
    }
  };

  const name = (item: PipelineItem) => (
    <Link to={adminCandidatePath(item.record_id)} className={linkClass}>
      <span dir="auto">{item.full_name}</span>
    </Link>
  );
  const since = (item: PipelineItem) =>
    t("dashboard.pipeline.since", {
      date: formatDay(item.entered_state_at, i18n.language),
    });
  const activity = (item: PipelineItem) =>
    item.last_activity_at
      ? formatDay(item.last_activity_at, i18n.language)
      : t("dashboard.pipeline.noActivity");

  return (
    <Page width="wide">
      <PageHeader
        title={t("dashboard.pipeline.title")}
        description={t("dashboard.pipeline.intro")}
      />
      <section aria-label={t("dashboard.pipeline.countsLabel")}>
        {counts.isError ? (
          <p className="text-muted-foreground text-sm">
            {t("dashboard.unavailable")}
          </p>
        ) : (
          <dl
            className="grid grid-cols-[repeat(auto-fit,minmax(9rem,1fr))] gap-3"
            data-testid="pipeline-counts"
          >
            {states.map((value) => (
              <div
                key={value}
                data-state={value}
                className="bg-card flex flex-col gap-1 rounded-md border p-3"
              >
                <dt className="text-muted-foreground text-sm">
                  {t(`candidate.states.${value}`)}
                </dt>
                <dd className="text-2xl font-semibold tabular-nums">
                  {counts.data?.counts[value] ?? "…"}
                </dd>
              </div>
            ))}
          </dl>
        )}
      </section>
      <FilterToolbar
        label={t("dashboard.pipeline.filters")}
        onReset={() => {
          setState("");
          setSearch("");
          setIncludeDeclined(false);
        }}
        resetDisabled={!state && !search && !includeDeclined}
      >
        <fieldset className="flex flex-wrap items-end gap-3">
          <legend className="sr-only">{t("dashboard.pipeline.filters")}</legend>
          <div className="flex min-w-0 flex-col gap-1">
            <label htmlFor="pipeline-state" className="text-sm font-medium">
              {t("dashboard.pipeline.state")}
            </label>
            <select
              id="pipeline-state"
              className={`${FIELD_CONTROL_CLASS} min-w-40 text-start`}
              value={state}
              onChange={(event) =>
                setState(event.target.value as LifecycleState | "")
              }
            >
              <option value="">{t("dashboard.pipeline.allStates")}</option>
              {states.map((value) => (
                <option key={value} value={value}>
                  {t(`candidate.states.${value}`)}
                </option>
              ))}
            </select>
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <label htmlFor="pipeline-q" className="text-sm font-medium">
              {t("dashboard.pipeline.search")}
            </label>
            <input
              id="pipeline-q"
              type="search"
              dir="auto"
              maxLength={100}
              className={`${FIELD_CONTROL_CLASS} min-w-40 text-start`}
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <label className="flex h-9 items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={includeDeclined}
              onChange={(event) => setIncludeDeclined(event.target.checked)}
            />
            {t("dashboard.pipeline.showDeclined")}
          </label>
        </fieldset>
      </FilterToolbar>
      <div
        role="tablist"
        aria-label={t("dashboard.pipeline.viewLabel")}
        className="flex gap-2"
      >
        {(["board", "table"] as const).map((value) => (
          <Button
            key={value}
            role="tab"
            aria-selected={view === value}
            variant={view === value ? "default" : "outline"}
            size="sm"
            onClick={() => choose(value)}
          >
            {t(`dashboard.pipeline.views.${value}`)}
          </Button>
        ))}
      </div>
      {items.some((item) => item.activity_partial) && (
        <p
          className="text-muted-foreground text-sm"
          data-testid="activity-partial"
        >
          {t("dashboard.pipeline.partial")}
        </p>
      )}
      {pages.isPending ? (
        <LoadingState />
      ) : pages.isError ? (
        <ErrorState
          message={t("dashboard.unavailable")}
          onRetry={() => void pages.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState title={t("dashboard.pipeline.empty")} />
      ) : view === "table" ? (
        <DataTable
          caption={t("dashboard.pipeline.title")}
          rows={items}
          rowKey={(item) => item.record_id}
          testId="pipeline-table"
          columns={[
            { id: "name", header: t("dashboard.pipeline.name"), cell: name },
            {
              id: "state",
              header: t("dashboard.pipeline.state"),
              cell: (item) => (
                <StatusBadge kind="lifecycle" value={item.lifecycle_state} />
              ),
            },
            {
              id: "since",
              header: t("dashboard.pipeline.inState"),
              cell: since,
            },
            {
              id: "activity",
              header: t("dashboard.pipeline.lastActivity"),
              cell: activity,
            },
          ]}
        />
      ) : (
        <div
          className="grid grid-cols-[repeat(auto-fit,minmax(14rem,1fr))] gap-4"
          data-testid="pipeline-board"
        >
          {states
            .filter((value) => !state || value === state)
            .map((value) => {
              const column = items.filter(
                (item) => item.lifecycle_state === value,
              );
              return (
                <section
                  key={value}
                  aria-label={t(`candidate.states.${value}`)}
                  className="bg-card flex min-w-0 flex-col gap-2 rounded-lg border p-3"
                >
                  <h2 className="text-sm font-semibold">
                    {t(`candidate.states.${value}`)}
                  </h2>
                  <ul className="flex flex-col gap-2">
                    {column.map((item) => (
                      <li
                        key={item.record_id}
                        className="bg-background flex flex-col gap-0.5 rounded-md border p-2"
                      >
                        {name(item)}
                        <span className="text-muted-foreground text-xs">
                          {since(item)}
                        </span>
                      </li>
                    ))}
                  </ul>
                </section>
              );
            })}
        </div>
      )}
      {pages.hasNextPage && (
        <Button
          variant="outline"
          className="self-start"
          disabled={pages.isFetchingNextPage}
          onClick={() => void pages.fetchNextPage()}
        >
          {t("jobs.actions.loadMore")}
        </Button>
      )}
    </Page>
  );
}

export default AdminPipelinePage;
