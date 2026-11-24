import { useTranslation } from "react-i18next";

import {
  FIELD_CONTROL_CLASS,
  FilterToolbar,
} from "@/components/patterns/FilterToolbar";

import {
  type AdminJobFilters,
  type CandidateJobFilters,
  EMPLOYMENT_TYPES,
  JOB_SOURCES,
  JOB_STATUSES,
  SENIORITIES,
} from "@/lib/jobs/jobsApi";

const selectClass = `${FIELD_CONTROL_CLASS} min-w-40 text-start`;

interface SelectProps<T extends string> {
  id: string;
  label: string;
  value: T | undefined;
  options: readonly T[];
  optionLabel: (option: T) => string;
  onChange: (value: T | undefined) => void;
}

function FilterSelect<T extends string>({
  id,
  label,
  value,
  options,
  optionLabel,
  onChange,
}: SelectProps<T>) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-1">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <select
        id={id}
        className={selectClass}
        value={value ?? ""}
        onChange={(event) =>
          onChange(
            event.target.value === "" ? undefined : (event.target.value as T),
          )
        }
      >
        <option value="">{t("jobs.filters.any")}</option>
        {options.map((option) => (
          <option key={option} value={option}>
            {optionLabel(option)}
          </option>
        ))}
      </select>
    </div>
  );
}

type JobFiltersProps =
  | {
      variant: "admin";
      value: AdminJobFilters;
      onChange: (value: AdminJobFilters) => void;
    }
  | {
      variant: "candidate";
      value: CandidateJobFilters;
      onChange: (value: CandidateJobFilters) => void;
    };

/** Filter controls; a filter can only narrow what the server already scopes. */
export function JobFilters(props: JobFiltersProps) {
  const { t } = useTranslation();
  const legend =
    props.variant === "admin"
      ? t("jobs.admin.filters")
      : t("jobs.candidate.filters");

  const active = Object.values(props.value).some((v) => v !== undefined);

  return (
    <FilterToolbar
      label={legend}
      onReset={() => props.onChange({})}
      resetDisabled={!active}
    >
      <fieldset className="flex flex-wrap items-end gap-3">
        <legend className="sr-only">{legend}</legend>
        <div className="flex flex-col gap-1">
          <label htmlFor="job-filter-q" className="text-sm font-medium">
            {t("jobs.admin.searchPlaceholder")}
          </label>
          <input
            id="job-filter-q"
            type="search"
            dir="auto"
            maxLength={100}
            placeholder={t("jobs.admin.searchPlaceholder")}
            className={selectClass}
            value={props.value.q ?? ""}
            onChange={(event) => {
              const q = event.target.value || undefined;
              if (props.variant === "admin")
                props.onChange({ ...props.value, q });
              else props.onChange({ ...props.value, q });
            }}
          />
        </div>
        <FilterSelect
          id="job-filter-source"
          label={t("jobs.fields.source")}
          value={props.value.source}
          options={JOB_SOURCES}
          optionLabel={(o) => t(`jobs.source.${o}`)}
          onChange={(source) => {
            if (props.variant === "admin")
              props.onChange({ ...props.value, source });
            else props.onChange({ ...props.value, source });
          }}
        />
        {props.variant === "admin" ? (
          <FilterSelect
            id="job-filter-status"
            label={t("jobs.fields.status")}
            value={props.value.status}
            options={JOB_STATUSES}
            optionLabel={(o) => t(`jobs.status.${o}`)}
            onChange={(status) => props.onChange({ ...props.value, status })}
          />
        ) : (
          <>
            <FilterSelect
              id="job-filter-type"
              label={t("jobs.fields.employmentType")}
              value={props.value.employment_type}
              options={EMPLOYMENT_TYPES}
              optionLabel={(o) => t(`jobs.employmentType.${o}`)}
              onChange={(employment_type) =>
                props.onChange({ ...props.value, employment_type })
              }
            />
            <FilterSelect
              id="job-filter-seniority"
              label={t("jobs.fields.seniority")}
              value={props.value.seniority}
              options={SENIORITIES}
              optionLabel={(o) => t(`jobs.seniority.${o}`)}
              onChange={(seniority) =>
                props.onChange({ ...props.value, seniority })
              }
            />
            <label className="flex h-9 items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={props.value.is_remote === true}
                onChange={(event) =>
                  props.onChange({
                    ...props.value,
                    is_remote: event.target.checked ? true : undefined,
                  })
                }
              />
              {t("jobs.candidate.remote")}
            </label>
          </>
        )}
      </fieldset>
    </FilterToolbar>
  );
}
