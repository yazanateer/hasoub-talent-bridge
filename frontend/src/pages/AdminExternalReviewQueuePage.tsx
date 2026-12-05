import { CircleAlert, CircleCheck } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router";

import { BidiText } from "@/components/BidiText";
import { DuplicateFlagBadge } from "@/components/externalJobs/DuplicateFlagBadge";
import { ExternalJobsTabs } from "@/components/externalJobs/ExternalJobsTabs";
import { inputClass } from "@/components/externalJobs/styles";
import { formatDateTime } from "@/components/jobs/format";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import { type Column, DataTable } from "@/components/patterns/DataTable";
import { FilterToolbar } from "@/components/patterns/FilterToolbar";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { TableLink } from "@/components/patterns/TableLink";
import { useToast } from "@/components/patterns/toastContext";
import { Button, buttonVariants } from "@/components/ui/button";
import { externalJobErrorKey } from "@/lib/externalJobs/errors";
import {
  DUPLICATE_STRENGTHS,
  type DuplicateStrength,
  type NeedsProcessingItem,
  PROVIDERS,
  type Provider,
  REVIEW_KINDS,
  type ReviewItemSummary,
  type ReviewKind,
  type ReviewQueueFilters,
} from "@/lib/externalJobs/externalJobsApi";
import { adminExternalReviewItemPath } from "@/lib/externalJobs/paths";
import {
  useExternalCompanies,
  useNeedsProcessing,
  useReviewQueue,
  useReviewQueueCount,
  useRetryNormalization,
} from "@/lib/externalJobs/useExternalJobs";

/** Set by the detail page after a decision, to announce it and offer the next item (24.7). */
export interface DecisionState {
  decision?: "approved" | "rejected";
  title?: string;
}

function SelectFilter<T extends string>({
  id,
  label,
  value,
  options,
  optionLabel,
  onChange,
}: {
  id: string;
  label: string;
  value: T | "";
  options: readonly T[];
  optionLabel: (value: T) => string;
  onChange: (value: T | "") => void;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex min-w-40 flex-col gap-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <select
        id={id}
        className={inputClass}
        value={value}
        onChange={(event) => onChange(event.target.value as T | "")}
      >
        <option value="">{t("externalJobs.queue.any")}</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {optionLabel(option)}
          </option>
        ))}
      </select>
    </div>
  );
}

function NeedsProcessing() {
  const { t, i18n } = useTranslation();
  const toast = useToast();
  const items = useNeedsProcessing();
  const retry = useRetryNormalization();
  const columns: Column<NeedsProcessingItem>[] = [
    {
      id: "title",
      header: t("externalJobs.queue.title"),
      cell: (item) => <BidiText>{item.title}</BidiText>,
    },
    {
      id: "company",
      header: t("externalJobs.queue.company"),
      cell: (item) => <BidiText>{item.company}</BidiText>,
    },
    {
      id: "status",
      header: t("externalJobs.queue.normalization"),
      cell: (item) =>
        t("externalJobs.queue.attempts", {
          status: t(`externalJobs.normalization.${item.normalization_status}`),
          count: item.normalization_attempts,
        }),
    },
    {
      id: "created",
      header: t("externalJobs.queue.firstSeen"),
      cell: (item) => formatDateTime(item.created_at, i18n.language),
    },
    {
      id: "actions",
      header: (
        <span className="sr-only">{t("externalJobs.queue.actions")}</span>
      ),
      cell: (item) => (
        <Button
          type="button"
          variant="outline"
          className="min-h-11"
          disabled={retry.isPending}
          onClick={() =>
            retry.mutate(item.id, {
              onSuccess: () =>
                toast({ message: t("externalJobs.queue.retried") }),
              onError: (error) =>
                toast({
                  tone: "error",
                  message: t(externalJobErrorKey(error)),
                }),
            })
          }
        >
          {t("externalJobs.queue.retry")}
        </Button>
      ),
    },
  ];
  return (
    <Panel
      title={t("externalJobs.queue.needsProcessingTitle")}
      description={t("externalJobs.queue.needsProcessingDescription")}
      testId="needs-processing"
    >
      {items.isPending ? (
        <LoadingState />
      ) : items.isError ? (
        <ErrorState
          message={t(externalJobErrorKey(items.error))}
          onRetry={() => void items.refetch()}
        />
      ) : items.data.length === 0 ? (
        <p className="text-muted-foreground text-sm">
          {t("externalJobs.queue.needsProcessingEmpty")}
        </p>
      ) : (
        <DataTable
          caption={t("externalJobs.queue.needsProcessingTitle")}
          columns={columns}
          rows={items.data}
          rowKey={(item) => item.id}
          rowTestId="needs-processing-row"
        />
      )}
    </Panel>
  );
}

/** The Review_Queue, oldest first, with filters, count and the needs-processing list (15, 24.1, 24.9). */
export function AdminExternalReviewQueuePage() {
  const { t, i18n } = useTranslation();
  const crumbs = useRouteBreadcrumbs();
  const decided = (useLocation().state ?? {}) as DecisionState;
  const [filters, setFilters] = useState<ReviewQueueFilters>({});
  const queue = useReviewQueue(filters);
  const count = useReviewQueueCount("HL_Admin");
  const companies = useExternalCompanies();
  const items = queue.data?.pages.flatMap((page) => page.items) ?? [];
  const next = items[0];
  const set = (patch: Partial<ReviewQueueFilters>) =>
    setFilters((current) => {
      const merged: ReviewQueueFilters = { ...current, ...patch };
      for (const key of Object.keys(merged) as (keyof ReviewQueueFilters)[]) {
        if (merged[key] === undefined) delete merged[key];
      }
      return merged;
    });
  const companyIds = (companies.data ?? []).map((company) => company.id);
  const companyName = (id: string) =>
    companies.data?.find((company) => company.id === id)?.display_name ?? id;

  const columns: Column<ReviewItemSummary>[] = [
    {
      id: "title",
      header: t("externalJobs.queue.title"),
      cell: (item) => (
        <TableLink to={adminExternalReviewItemPath(item.id)}>
          <BidiText>{item.title}</BidiText>
        </TableLink>
      ),
    },
    {
      id: "company",
      header: t("externalJobs.queue.company"),
      cell: (item) => <BidiText>{item.company}</BidiText>,
    },
    {
      id: "provider",
      header: t("externalJobs.sources.provider"),
      cell: (item) => t(`externalJobs.provider.${item.provider}`),
    },
    {
      id: "location",
      header: t("externalJobs.queue.location"),
      cell: (item) => <BidiText>{item.location}</BidiText>,
    },
    {
      id: "kind",
      header: t("externalJobs.queue.kind"),
      cell: (item) => t(`externalJobs.kind.${item.kind}`),
    },
    {
      id: "firstSeen",
      header: t("externalJobs.queue.firstSeen"),
      cell: (item) => formatDateTime(item.first_seen_at, i18n.language),
    },
    {
      id: "duplicate",
      header: t("externalJobs.queue.duplicate"),
      cell: (item) =>
        item.duplicate_strength ? (
          <DuplicateFlagBadge strength={item.duplicate_strength} />
        ) : (
          <span className="text-muted-foreground">
            {t("externalJobs.queue.noDuplicate")}
          </span>
        ),
    },
    {
      id: "warnings",
      header: t("externalJobs.queue.warnings"),
      cell: (item) =>
        item.has_warnings ? (
          <span
            className="inline-flex items-center gap-1"
            data-testid="has-warnings"
          >
            <CircleAlert
              aria-hidden="true"
              className="text-destructive size-4"
            />
            {t("externalJobs.queue.hasWarnings")}
          </span>
        ) : (
          <span className="text-muted-foreground inline-flex items-center gap-1">
            <CircleCheck aria-hidden="true" className="size-4" />
            {t("externalJobs.queue.noWarnings")}
          </span>
        ),
    },
  ];

  return (
    <Page>
      <PageHeader
        breadcrumbs={crumbs}
        title={t("externalJobs.queue.pageTitle")}
        description={t("externalJobs.queue.description")}
        meta={
          count.isSuccess && (
            <span data-testid="review-count" className="tabular-nums">
              {t("externalJobs.queue.count", { count: count.data })}
            </span>
          )
        }
      />
      <ExternalJobsTabs />
      <div role="status" aria-live="polite" data-testid="decision-announcement">
        {decided.decision && (
          <div className="bg-card flex flex-wrap items-center gap-3 rounded-lg border p-4 text-sm">
            <span>
              {t(`externalJobs.decision.${decided.decision}`, {
                title: decided.title ?? "",
              })}
            </span>
            {next && (
              <Link
                to={adminExternalReviewItemPath(next.id)}
                className={buttonVariants({ className: "ms-auto min-h-11" })}
                data-testid="next-item"
              >
                {t("externalJobs.decision.next")}
              </Link>
            )}
          </div>
        )}
      </div>
      <FilterToolbar
        label={t("externalJobs.queue.filters")}
        onReset={() => setFilters({})}
        resetDisabled={Object.keys(filters).length === 0}
        resetClassName="min-h-11"
      >
        <SelectFilter
          id="filter-company"
          label={t("externalJobs.queue.company")}
          value={filters.company_id ?? ""}
          options={companyIds}
          optionLabel={companyName}
          onChange={(v) => set({ company_id: v || undefined })}
        />
        <SelectFilter<Provider>
          id="filter-provider"
          label={t("externalJobs.sources.provider")}
          value={filters.provider ?? ""}
          options={PROVIDERS}
          optionLabel={(v) => t(`externalJobs.provider.${v}`)}
          onChange={(v) => set({ provider: v || undefined })}
        />
        <SelectFilter<ReviewKind>
          id="filter-kind"
          label={t("externalJobs.queue.kind")}
          value={filters.kind ?? ""}
          options={REVIEW_KINDS.filter((k) => k !== "change_of_rejected")}
          optionLabel={(v) => t(`externalJobs.kind.${v}`)}
          onChange={(v) => set({ kind: v || undefined })}
        />
        <SelectFilter<DuplicateStrength>
          id="filter-duplicate"
          label={t("externalJobs.queue.duplicate")}
          value={filters.duplicate_strength ?? ""}
          options={DUPLICATE_STRENGTHS}
          optionLabel={(v) => t(`externalJobs.duplicate.${v}`)}
          onChange={(v) => set({ duplicate_strength: v || undefined })}
        />
        <SelectFilter<"yes" | "no">
          id="filter-warnings"
          label={t("externalJobs.queue.warnings")}
          value={
            filters.has_warnings === undefined
              ? ""
              : filters.has_warnings
                ? "yes"
                : "no"
          }
          options={["yes", "no"]}
          optionLabel={(v) =>
            t(
              v === "yes"
                ? "externalJobs.queue.hasWarnings"
                : "externalJobs.queue.noWarnings",
            )
          }
          onChange={(v) =>
            set({ has_warnings: v === "" ? undefined : v === "yes" })
          }
        />
      </FilterToolbar>
      {queue.isPending ? (
        <LoadingState />
      ) : queue.isError ? (
        <ErrorState
          message={t(externalJobErrorKey(queue.error))}
          onRetry={() => void queue.refetch()}
        />
      ) : items.length === 0 ? (
        <EmptyState title={t("externalJobs.queue.empty")} />
      ) : (
        <>
          <DataTable
            caption={t("externalJobs.queue.caption")}
            columns={columns}
            rows={items}
            rowKey={(item) => item.id}
            testId="review-queue"
            rowTestId="review-queue-row"
          />
          {queue.hasNextPage && (
            <Button
              type="button"
              variant="outline"
              className="min-h-11 w-fit"
              disabled={queue.isFetchingNextPage}
              onClick={() => void queue.fetchNextPage()}
            >
              {t("common.loadMore")}
            </Button>
          )}
        </>
      )}
      <NeedsProcessing />
    </Page>
  );
}

export default AdminExternalReviewQueuePage;
