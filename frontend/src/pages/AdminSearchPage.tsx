import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { z } from "zod";

import { SearchExplanation } from "@/components/SearchExplanation";
import { Button } from "@/components/ui/button";
import { LIFECYCLE_STATES } from "@/lib/candidates/candidatesApi";
import { adminCandidatePath } from "@/lib/candidates/paths";
import {
  MAX_QUERY_LENGTH,
  type SearchRequest,
} from "@/lib/matching/matchingApi";
import { useAdminSearch } from "@/lib/matching/useMatching";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";

const PAGE_SIZE = 25;

const searchSchema = z.object({
  skills: z.string(),
  education: z.string(),
  location: z.string(),
  lifecycle_state: z.string(),
  min_years: z
    .string()
    .trim()
    .regex(/^(\d{1,2})?$/, "matching.search.errors.minYears"),
  available: z.enum(["", "yes", "no"]),
  query: z
    .string()
    .max(MAX_QUERY_LENGTH, "matching.search.errors.queryTooLong"),
});

type SearchForm = z.infer<typeof searchSchema>;

const EMPTY_FORM: SearchForm = {
  skills: "",
  education: "",
  location: "",
  lifecycle_state: "",
  min_years: "",
  available: "",
  query: "",
};

function orNull(value: string): string | null {
  const trimmed = value.trim();
  return trimmed === "" ? null : trimmed;
}

/** The form values as SearchIn; every filter key is sent, empty ones as null. */
function toRequest(values: SearchForm, page: number): SearchRequest {
  return {
    filters: {
      skills: values.skills
        .split(",")
        .map((skill) => skill.trim())
        .filter(Boolean),
      education: orNull(values.education),
      location: orNull(values.location),
      lifecycle_state: orNull(values.lifecycle_state),
      min_years: values.min_years.trim() ? Number(values.min_years) : null,
      available: values.available === "" ? null : values.available === "yes",
    },
    query: orNull(values.query),
    page,
    page_size: PAGE_SIZE,
  };
}

const inputClass =
  "border-input bg-background focus-visible:ring-ring aria-invalid:border-destructive w-full rounded-lg border px-3 py-2 text-start outline-none focus-visible:ring-3";

export function AdminSearchPage() {
  const { t } = useTranslation();
  const search = useAdminSearch();
  const [lastRequest, setLastRequest] = useState<SearchRequest | null>(null);
  const {
    register,
    handleSubmit,
    control,
    formState: { errors },
  } = useForm<SearchForm>({
    resolver: zodResolver(searchSchema),
    defaultValues: EMPTY_FORM,
  });
  const queryLength = useWatch({ control, name: "query" }).length;

  function run(request: SearchRequest) {
    setLastRequest(request);
    void search.mutateAsync(request).catch(() => undefined);
  }

  const onSubmit = handleSubmit((values) => run(toRequest(values, 1)));

  const result = search.data;
  const page = lastRequest?.page ?? 1;
  const lastPage = result
    ? Math.max(1, Math.ceil(result.total / PAGE_SIZE))
    : 1;

  return (
    <Page>
      <PageHeader
        title={t("matching.search.title")}
        description={t("matching.search.intro")}
      />

      <form
        noValidate
        onSubmit={onSubmit}
        className="flex flex-col gap-4 rounded-lg border p-4"
      >
        <div className="flex flex-col gap-1">
          <label htmlFor="search-query" className="font-medium">
            {t("matching.search.query")}
          </label>
          <textarea
            id="search-query"
            rows={3}
            maxLength={MAX_QUERY_LENGTH}
            aria-invalid={errors.query ? true : undefined}
            aria-describedby="search-query-hint"
            placeholder={t("matching.search.queryPlaceholder")}
            className={inputClass}
            {...register("query")}
          />
          <p id="search-query-hint" className="text-muted-foreground text-sm">
            {t("matching.search.queryCounter", {
              count: queryLength,
              max: MAX_QUERY_LENGTH,
            })}
          </p>
          {errors.query?.message && (
            <p className="text-destructive text-sm">
              {t(errors.query.message, { max: MAX_QUERY_LENGTH })}
            </p>
          )}
        </div>

        <fieldset className="grid gap-4 sm:grid-cols-2">
          <legend className="mb-2 font-medium">
            {t("matching.search.filtersTitle")}
          </legend>
          <div className="flex flex-col gap-1">
            <label htmlFor="search-skills">
              {t("matching.search.filters.skills")}
            </label>
            <input
              id="search-skills"
              aria-describedby="search-skills-hint"
              className={inputClass}
              {...register("skills")}
            />
            <p
              id="search-skills-hint"
              className="text-muted-foreground text-sm"
            >
              {t("candidate.listHint")}
            </p>
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor="search-education">
              {t("matching.search.filters.education")}
            </label>
            <input
              id="search-education"
              className={inputClass}
              {...register("education")}
            />
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor="search-location">
              {t("matching.search.filters.location")}
            </label>
            <input
              id="search-location"
              className={inputClass}
              {...register("location")}
            />
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor="search-stage">
              {t("matching.search.filters.lifecycle_state")}
            </label>
            <select
              id="search-stage"
              className={inputClass}
              {...register("lifecycle_state")}
            >
              <option value="">{t("matching.search.any")}</option>
              {LIFECYCLE_STATES.filter((state) => state !== "Declined").map(
                (state) => (
                  <option key={state} value={state}>
                    {t(`candidate.states.${state}`)}
                  </option>
                ),
              )}
            </select>
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor="search-min-years">
              {t("matching.search.filters.min_years")}
            </label>
            <input
              id="search-min-years"
              inputMode="numeric"
              aria-invalid={errors.min_years ? true : undefined}
              className={inputClass}
              {...register("min_years")}
            />
            {errors.min_years?.message && (
              <p className="text-destructive text-sm">
                {t(errors.min_years.message)}
              </p>
            )}
          </div>
          <div className="flex flex-col gap-1">
            <label htmlFor="search-available">
              {t("matching.search.filters.available")}
            </label>
            <select
              id="search-available"
              className={inputClass}
              {...register("available")}
            >
              <option value="">{t("matching.search.any")}</option>
              <option value="yes">{t("matching.search.yes")}</option>
              <option value="no">{t("matching.search.no")}</option>
            </select>
          </div>
        </fieldset>

        <div>
          <Button type="submit" disabled={search.isPending}>
            {search.isPending
              ? t("matching.search.searching")
              : t("matching.search.submit")}
          </Button>
        </div>
      </form>

      {search.isError && (
        <p role="alert" className="text-destructive">
          {t("matching.errors.generic")}
        </p>
      )}

      {result &&
        (result.no_match || result.items.length === 0 ? (
          <p data-testid="search-no-match" className="font-medium">
            {t("matching.search.noMatch")}
          </p>
        ) : (
          <section className="flex flex-col gap-3">
            <h2 className="text-xl font-semibold">
              {t("matching.search.resultsTitle", { total: result.total })}
            </h2>
            <ol className="flex flex-col gap-3">
              {result.items.map((hit) => (
                <li
                  key={hit.record_id}
                  data-testid="search-hit"
                  className="flex flex-col gap-2 rounded-lg border p-4"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <Link
                      to={adminCandidatePath(hit.record_id)}
                      className="text-primary font-medium underline-offset-4 hover:underline"
                    >
                      {hit.full_name}
                    </Link>
                    <span className="text-muted-foreground text-sm">
                      {t(`candidate.states.${hit.lifecycle_state}`, {
                        defaultValue: hit.lifecycle_state,
                      })}
                    </span>
                  </div>
                  <SearchExplanation explanation={hit.explanation} />
                </li>
              ))}
            </ol>
            {lastPage > 1 && lastRequest && (
              <div className="flex items-center gap-2">
                <Button
                  variant="outline"
                  disabled={page <= 1 || search.isPending}
                  onClick={() => run({ ...lastRequest, page: page - 1 })}
                >
                  {t("matching.search.previous")}
                </Button>
                <span className="text-sm">
                  {t("matching.search.page", { page, total: lastPage })}
                </span>
                <Button
                  variant="outline"
                  disabled={page >= lastPage || search.isPending}
                  onClick={() => run({ ...lastRequest, page: page + 1 })}
                >
                  {t("matching.search.next")}
                </Button>
              </div>
            )}
          </section>
        ))}
    </Page>
  );
}

export default AdminSearchPage;
