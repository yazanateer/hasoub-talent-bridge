import { Search } from "lucide-react";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useSearchParams } from "react-router";

import { BidiText } from "@/components/BidiText";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { type Column, DataTable } from "@/components/patterns/DataTable";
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
import { TableLink } from "@/components/patterns/TableLink";
import { Button, buttonVariants } from "@/components/ui/button";
import type { CandidateRecordAdmin } from "@/lib/candidates/adminApi";
import {
  LIFECYCLE_STATES,
  type LifecycleState,
} from "@/lib/candidates/candidatesApi";
import {
  adminCandidateFilePath,
  adminCandidatePath,
} from "@/lib/candidates/paths";
import { useCandidatePage } from "@/lib/candidates/useCandidateDirectory";
import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";
import { ADMIN_SEARCH_PATH } from "@/lib/matching/paths";
import { useDebouncedValue } from "@/lib/useDebouncedValue";

const SEARCH_DEBOUNCE_MS = 300;
const SEARCH_MAX = 100;

function asState(value: string | null): LifecycleState | undefined {
  return (LIFECYCLE_STATES as readonly string[]).includes(value ?? "")
    ? (value as LifecycleState)
    : undefined;
}

/**
 * HL_Admin directory of every current Candidate_Record (requirements 6.8,
 * 6.13, 6.14). List pattern; search and status live in the address so back,
 * forward and shared links keep them.
 */
export function AdminCandidatesPage() {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  const [params, setParams] = useSearchParams();
  const q = (params.get("q") ?? "").slice(0, SEARCH_MAX);
  const state = asState(params.get("state"));
  const [text, setText] = useState(q);
  const debounced = useDebouncedValue(text, SEARCH_DEBOUNCE_MS);

  // Typing updates the address after a pause; the address drives the query.
  useEffect(() => {
    const next = debounced.trim();
    if (next === q) return;
    setParams(
      (current) => {
        const updated = new URLSearchParams(current);
        if (next) updated.set("q", next);
        else updated.delete("q");
        return updated;
      },
      { replace: true },
    );
  }, [debounced, q, setParams]);

  const list = useCandidatePage({ state, q: q || undefined });
  const records = list.data?.pages.flatMap((page) => page.items) ?? [];
  const total = list.data?.pages.at(-1)?.total;

  const setState = (value: string) => {
    setParams((current) => {
      const updated = new URLSearchParams(current);
      if (value) updated.set("state", value);
      else updated.delete("state");
      return updated;
    });
  };

  const reset = () => {
    setText("");
    setParams(new URLSearchParams());
  };

  const columns: Column<CandidateRecordAdmin>[] = [
    {
      id: "name",
      header: t("registrations.columns.name"),
      cell: (record) => (
        <TableLink to={adminCandidatePath(record.id)}>
          <BidiText>{record.full_name}</BidiText>
        </TableLink>
      ),
    },
    {
      id: "status",
      header: t("registrations.columns.status"),
      cell: (record) => (
        <StatusBadge
          kind="lifecycle"
          value={record.lifecycle_state}
          testId="directory-status"
        />
      ),
    },
    {
      id: "location",
      header: t("registrations.columns.location"),
      cell: (record) =>
        record.location ? (
          <BidiText>{record.location}</BidiText>
        ) : (
          <span className="text-muted-foreground">
            {t("common.notProvided")}
          </span>
        ),
    },
    {
      id: "registered",
      header: t("registrations.columns.registered"),
      cell: (record) => (
        <time dateTime={record.created_at}>
          {formatDateTime(record.created_at)}
        </time>
      ),
    },
    {
      id: "file",
      header: t("directory.columns.file"),
      cell: (record) => (
        <Link
          to={adminCandidateFilePath(record.id)}
          className="text-brand font-medium underline-offset-4 hover:underline"
        >
          {t("directory.openFile")}
        </Link>
      ),
    },
  ];

  const filtersActive = Boolean(q || state || text);

  return (
    <Page>
      <PageHeader
        title={t("directory.title")}
        description={t("directory.description")}
        actions={
          <Link
            to={ADMIN_SEARCH_PATH}
            className={buttonVariants({ variant: "outline", size: "lg" })}
          >
            <Search aria-hidden="true" data-icon="inline-start" />
            {t("directory.searchLink")}
          </Link>
        }
      />
      <FilterToolbar
        label={t("directory.filters")}
        onReset={reset}
        resetDisabled={!filtersActive}
      >
        <div className="flex min-w-60 flex-1 flex-col gap-1.5">
          <label htmlFor="directory-q" className="text-sm font-medium">
            {t("directory.search")}
          </label>
          <div className="relative">
            <Search
              aria-hidden="true"
              className="text-muted-foreground pointer-events-none absolute start-3 top-1/2 size-4 -translate-y-1/2"
            />
            <input
              id="directory-q"
              type="search"
              value={text}
              maxLength={SEARCH_MAX}
              placeholder={t("directory.searchPlaceholder")}
              onChange={(event) => setText(event.target.value)}
              className={`${FIELD_CONTROL_CLASS} ps-9`}
            />
          </div>
        </div>
        <div className="flex min-w-48 flex-col gap-1.5">
          <label htmlFor="directory-state" className="text-sm font-medium">
            {t("directory.state")}
          </label>
          <select
            id="directory-state"
            value={state ?? ""}
            onChange={(event) => setState(event.target.value)}
            className={FIELD_CONTROL_CLASS}
          >
            <option value="">{t("directory.allStates")}</option>
            {LIFECYCLE_STATES.map((value) => (
              <option key={value} value={value}>
                {t(`candidate.states.${value}`)}
              </option>
            ))}
          </select>
        </div>
      </FilterToolbar>
      {list.isPending ? (
        <LoadingState />
      ) : list.isError ? (
        <ErrorState
          message={t("directory.loadError")}
          onRetry={() => void list.refetch()}
        />
      ) : records.length === 0 ? (
        <EmptyState
          testId="directory-empty"
          title={t("directory.empty")}
          description={t("directory.emptyBody")}
          action={
            filtersActive ? (
              <Button type="button" variant="outline" onClick={reset}>
                {t("directory.clear")}
              </Button>
            ) : undefined
          }
        />
      ) : (
        <>
          {total !== undefined && (
            <p
              role="status"
              className="text-muted-foreground text-sm tabular-nums"
            >
              {t("directory.count", { count: total })}
            </p>
          )}
          <DataTable
            caption={t("directory.caption")}
            columns={columns}
            rows={records}
            rowKey={(record) => record.id}
            rowTestId="directory-row"
          />
          {list.hasNextPage && (
            <Button
              type="button"
              variant="outline"
              className="self-start"
              disabled={list.isFetchingNextPage}
              onClick={() => void list.fetchNextPage()}
            >
              {list.isFetchingNextPage
                ? t("common.loading")
                : t("common.loadMore")}
            </Button>
          )}
        </>
      )}
    </Page>
  );
}

export default AdminCandidatesPage;
