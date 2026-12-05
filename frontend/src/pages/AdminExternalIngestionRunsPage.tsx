import { Play } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { BidiText } from "@/components/BidiText";
import { ExternalJobsTabs } from "@/components/externalJobs/ExternalJobsTabs";
import { RunError } from "@/components/externalJobs/RunError";
import { RunOutcomeBadge } from "@/components/externalJobs/RunOutcomeBadge";
import { inputClass } from "@/components/externalJobs/styles";
import { formatDateTime } from "@/components/jobs/format";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import { type Column, DataTable } from "@/components/patterns/DataTable";
import { FormError } from "@/components/patterns/FormField";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { Button } from "@/components/ui/button";
import { conflictStatus, externalJobErrorKey } from "@/lib/externalJobs/errors";
import type {
  IngestionRun,
  SourceRun,
} from "@/lib/externalJobs/externalJobsApi";
import {
  useExternalCompanies,
  useIngestionRun,
  useIngestionRuns,
  useStartRun,
  useTriggerState,
} from "@/lib/externalJobs/useExternalJobs";

/** "Run now" for every Source or one Source, shown only while the trigger is enabled (6.3, 23.7). */
function RunNow({ activeRunId }: { activeRunId: string | null }) {
  const { t } = useTranslation();
  const companies = useExternalCompanies();
  const start = useStartRun();
  const [sourceId, setSourceId] = useState("");
  const sources = (companies.data ?? []).flatMap((company) =>
    company.sources
      .filter((source) => source.enabled)
      .map((source) => ({ company, source })),
  );
  const failure = start.error;
  const running = activeRunId !== null;
  return (
    <Panel
      title={t("externalJobs.runs.runNowTitle")}
      description={t("externalJobs.runs.runNowDescription")}
      testId="run-now"
    >
      <p role="status" className="text-sm" data-testid="active-run">
        {running
          ? t("externalJobs.runs.active", { id: activeRunId })
          : t("externalJobs.runs.idle")}
      </p>
      <div className="flex flex-wrap items-end gap-3">
        <Button
          type="button"
          size="lg"
          className="min-h-11"
          disabled={running || start.isPending}
          onClick={() => start.mutate(null)}
        >
          <Play aria-hidden="true" data-icon="inline-start" />
          {t("externalJobs.runs.runAll")}
        </Button>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="run-source" className="text-sm font-medium">
            {t("externalJobs.runs.oneSource")}
          </label>
          <select
            id="run-source"
            className={inputClass}
            value={sourceId}
            onChange={(event) => setSourceId(event.target.value)}
          >
            <option value="">{t("externalJobs.runs.chooseSource")}</option>
            {sources.map(({ company, source }) => (
              <option key={source.id} value={source.id}>
                {t("externalJobs.runs.sourceOption", {
                  company: company.display_name,
                  source: source.source_identifier,
                })}
              </option>
            ))}
          </select>
        </div>
        <Button
          type="button"
          variant="outline"
          size="lg"
          className="min-h-11"
          disabled={running || start.isPending || sourceId === ""}
          onClick={() => start.mutate(sourceId)}
        >
          {t("externalJobs.runs.runOne")}
        </Button>
      </div>
      <FormError
        testId="run-now-error"
        message={
          failure &&
          t(externalJobErrorKey(failure), { id: conflictStatus(failure) })
        }
      />
    </Panel>
  );
}

function RunDetail({ runId, polling }: { runId: string; polling: boolean }) {
  const { t, i18n } = useTranslation();
  const run = useIngestionRun(runId, polling);
  const columns: Column<SourceRun>[] = [
    {
      id: "company",
      header: t("externalJobs.runs.company"),
      cell: (row) => <BidiText>{row.external_company}</BidiText>,
    },
    {
      id: "provider",
      header: t("externalJobs.sources.provider"),
      cell: (row) => t(`externalJobs.provider.${row.provider}`),
    },
    {
      id: "outcome",
      header: t("externalJobs.runs.outcome"),
      className: "min-w-56",
      cell: (row) => (
        <div className="flex flex-col gap-1">
          <RunOutcomeBadge outcome={row.outcome} />
          <RunError category={row.error_category} message={row.error_message} />
        </div>
      ),
    },
    {
      id: "counts",
      header: t("externalJobs.runs.counts"),
      cell: (row) => (
        <span className="text-sm">
          {t("externalJobs.runs.countsValue", { ...row.counts })}
        </span>
      ),
    },
    {
      id: "ended",
      header: t("externalJobs.runs.ended"),
      cell: (row) => formatDateTime(row.ended_at, i18n.language),
    },
  ];
  return (
    <Panel title={t("externalJobs.runs.sourceRunsTitle")} testId="run-detail">
      {run.isPending ? (
        <LoadingState />
      ) : run.isError ? (
        <ErrorState
          message={t(externalJobErrorKey(run.error))}
          onRetry={() => void run.refetch()}
        />
      ) : run.data.source_runs.length === 0 ? (
        <EmptyState title={t("externalJobs.runs.noSourceRuns")} />
      ) : (
        <DataTable
          caption={t("externalJobs.runs.sourceRunsTitle")}
          columns={columns}
          rows={run.data.source_runs}
          rowKey={(row) => row.id}
          rowTestId="source-run-row"
        />
      )}
    </Panel>
  );
}

/** Ingestion_Runs newest first, one run's Source_Runs, and the manual trigger (23.5-23.7). */
export function AdminExternalIngestionRunsPage() {
  const { t, i18n } = useTranslation();
  const crumbs = useRouteBreadcrumbs();
  const trigger = useTriggerState();
  const activeRunId = trigger.data?.active_run_id ?? null;
  const runs = useIngestionRuns(activeRunId !== null);
  const [selected, setSelected] = useState<string | null>(null);

  const columns: Column<IngestionRun>[] = [
    {
      id: "started",
      header: t("externalJobs.runs.started"),
      cell: (run) => formatDateTime(run.started_at, i18n.language),
    },
    {
      id: "trigger",
      header: t("externalJobs.runs.trigger"),
      cell: (run) => t(`externalJobs.trigger.${run.trigger}`),
    },
    {
      id: "outcome",
      header: t("externalJobs.runs.outcome"),
      cell: (run) => <RunOutcomeBadge outcome={run.outcome} />,
    },
    {
      id: "ended",
      header: t("externalJobs.runs.ended"),
      cell: (run) =>
        run.ended_at ? formatDateTime(run.ended_at, i18n.language) : "",
    },
    {
      id: "actions",
      header: <span className="sr-only">{t("externalJobs.runs.actions")}</span>,
      cell: (run) => (
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          aria-pressed={selected === run.id}
          onClick={() => setSelected(run.id)}
        >
          {t("externalJobs.runs.showSources")}
        </Button>
      ),
    },
  ];

  return (
    <Page>
      <PageHeader
        breadcrumbs={crumbs}
        title={t("externalJobs.runs.title")}
        description={t("externalJobs.runs.description")}
      />
      <ExternalJobsTabs />
      {trigger.data?.enabled && <RunNow activeRunId={activeRunId} />}
      {runs.isPending ? (
        <LoadingState />
      ) : runs.isError ? (
        <ErrorState
          message={t(externalJobErrorKey(runs.error))}
          onRetry={() => void runs.refetch()}
        />
      ) : runs.data.length === 0 ? (
        <EmptyState title={t("externalJobs.runs.empty")} />
      ) : (
        <DataTable
          caption={t("externalJobs.runs.caption")}
          columns={columns}
          rows={runs.data}
          rowKey={(run) => run.id}
          testId="ingestion-runs"
          rowTestId="ingestion-run-row"
        />
      )}
      {selected && (
        <RunDetail runId={selected} polling={selected === activeRunId} />
      )}
    </Page>
  );
}

export default AdminExternalIngestionRunsPage;
