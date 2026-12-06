import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import {
  FIELD_CONTROL_CLASS,
  FilterToolbar,
} from "@/components/patterns/FilterToolbar";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { MatchMyCvCta } from "@/components/jobs/MatchMyCvCta";
import { PublicJobCard } from "@/components/jobs/PublicJobCard";
import { Button, buttonVariants } from "@/components/ui/button";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { REGISTER_PATH } from "@/lib/auth/paths";
import { SENIORITIES, type Seniority } from "@/lib/jobs/jobsApi";
import type { PublicJobFilters } from "@/lib/jobs/publicJobsApi";
import { usePublicJobs } from "@/lib/jobs/usePublicJobs";

const controlClass = `${FIELD_CONTROL_CLASS} min-w-40 text-start`;
/** Typing waits this long before asking the server, to spare the rate limit. */
const SEARCH_DELAY_MS = 300;

function useDebounced<T>(value: T, delay: number): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = window.setTimeout(() => setDebounced(value), delay);
    return () => window.clearTimeout(timer);
  }, [value, delay]);
  return debounced;
}

function Actions() {
  const { t } = useTranslation();
  return (
    <div className="flex flex-wrap justify-center gap-3">
      <Link
        to={REGISTER_PATH}
        className={buttonVariants({ variant: "brand", size: "lg" })}
      >
        {t("landing.register")}
      </Link>
      <Link
        to={SIGN_IN_PATH}
        className={buttonVariants({ variant: "outline", size: "lg" })}
      >
        {t("landing.signIn")}
      </Link>
    </div>
  );
}

/**
 * The Public_Job_Board (public-job-board 1): open jobs for Visitors, newest
 * first, with search, location, remote and seniority filters and "Load more".
 * No session is needed and no candidate data or score is shown.
 */
export function PublicJobBoard() {
  const { t } = useTranslation();
  const [q, setQ] = useState("");
  const [location, setLocation] = useState("");
  const [isRemote, setIsRemote] = useState(false);
  const [seniority, setSeniority] = useState<Seniority | undefined>();
  const typed = useDebounced({ q, location }, SEARCH_DELAY_MS);
  const filters: PublicJobFilters = {
    ...(typed.q.trim() ? { q: typed.q.trim() } : {}),
    ...(typed.location.trim() ? { location: typed.location.trim() } : {}),
    ...(isRemote ? { is_remote: true } : {}),
    ...(seniority ? { seniority } : {}),
  };
  const jobs = usePublicJobs(filters);
  const items = jobs.data?.pages.flatMap((page) => page.items) ?? [];
  const active = Boolean(q || location || isRemote || seniority);

  // After "Load more", focus moves to the first new card (NFR 3.1).
  const listRef = useRef<HTMLTableSectionElement>(null);
  const focusFrom = useRef<number | null>(null);
  useEffect(() => {
    const from = focusFrom.current;
    if (from === null || items.length <= from) return;
    focusFrom.current = null;
    listRef.current?.querySelectorAll<HTMLAnchorElement>("tr a")[from]?.focus();
  }, [items.length]);

  return (
    <section
      aria-labelledby="public-jobs-title"
      className="wide:px-6 mx-auto flex w-full max-w-6xl flex-col gap-4 px-4 py-10"
    >
      <h2
        id="public-jobs-title"
        className="text-2xl font-semibold tracking-tight"
      >
        {t("publicJobs.title")}
      </h2>
      <MatchMyCvCta />
      <FilterToolbar
        label={t("publicJobs.filters")}
        onReset={() => {
          setQ("");
          setLocation("");
          setIsRemote(false);
          setSeniority(undefined);
        }}
        resetDisabled={!active}
      >
        <fieldset className="flex flex-wrap items-end gap-3">
          <legend className="sr-only">{t("publicJobs.filters")}</legend>
          <div className="flex min-w-0 flex-col gap-1">
            <label htmlFor="public-job-q" className="text-sm font-medium">
              {t("publicJobs.search")}
            </label>
            <input
              id="public-job-q"
              type="search"
              dir="auto"
              maxLength={100}
              className={controlClass}
              value={q}
              onChange={(event) => setQ(event.target.value)}
            />
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <label
              htmlFor="public-job-location"
              className="text-sm font-medium"
            >
              {t("jobs.fields.location")}
            </label>
            <input
              id="public-job-location"
              type="search"
              dir="auto"
              maxLength={100}
              className={controlClass}
              value={location}
              onChange={(event) => setLocation(event.target.value)}
            />
          </div>
          <div className="flex min-w-0 flex-col gap-1">
            <label
              htmlFor="public-job-seniority"
              className="text-sm font-medium"
            >
              {t("jobs.fields.seniority")}
            </label>
            <select
              id="public-job-seniority"
              className={controlClass}
              value={seniority ?? ""}
              onChange={(event) =>
                setSeniority(
                  event.target.value === ""
                    ? undefined
                    : (event.target.value as Seniority),
                )
              }
            >
              <option value="">{t("jobs.filters.any")}</option>
              {SENIORITIES.map((option) => (
                <option key={option} value={option}>
                  {t(`jobs.seniority.${option}`)}
                </option>
              ))}
            </select>
          </div>
          <label className="flex h-9 items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={isRemote}
              onChange={(event) => setIsRemote(event.target.checked)}
            />
            {t("jobs.candidate.remote")}
          </label>
        </fieldset>
      </FilterToolbar>
      {jobs.isPending ? (
        <LoadingState />
      ) : jobs.isError ? (
        <>
          <ErrorState
            message={t("publicJobs.error")}
            onRetry={() => void jobs.refetch()}
          />
          <Actions />
        </>
      ) : items.length === 0 ? (
        <EmptyState
          title={t(active ? "publicJobs.emptyFiltered" : "publicJobs.empty")}
          action={<Actions />}
          testId="public-jobs-empty"
        />
      ) : (
        <div className="bg-card overflow-x-auto rounded-lg border">
          <table className="w-full min-w-[40rem] text-sm">
            <caption className="sr-only">{t("publicJobs.title")}</caption>
            <thead className="text-muted-foreground border-b">
              <tr>
                <th scope="col" className="px-3 py-2 text-start font-medium">
                  {t("jobs.fields.title")}
                </th>
                <th scope="col" className="px-3 py-2 text-start font-medium">
                  {t("jobs.fields.companyName")}
                </th>
                <th scope="col" className="px-3 py-2 text-start font-medium">
                  {t("jobs.fields.location")}
                </th>
                <th scope="col" className="px-3 py-2 text-start font-medium">
                  {t("jobs.fields.seniority")}
                </th>
                <th scope="col" className="px-3 py-2 text-start font-medium">
                  {t("publicJobs.closesColumn")}
                </th>
              </tr>
            </thead>
            <tbody ref={listRef}>
              {items.map((job) => (
                <PublicJobCard key={job.id} job={job} />
              ))}
            </tbody>
          </table>
        </div>
      )}
      {jobs.hasNextPage && (
        <Button
          variant="outline"
          className="self-start"
          disabled={jobs.isFetchingNextPage}
          onClick={() => {
            focusFrom.current = items.length;
            void jobs.fetchNextPage();
          }}
        >
          {t("jobs.actions.loadMore")}
        </Button>
      )}
    </section>
  );
}
