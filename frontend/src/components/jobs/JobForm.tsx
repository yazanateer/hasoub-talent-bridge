import { zodResolver } from "@hookform/resolvers/zod";
import type { ReactNode } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { SkillListInput } from "@/components/jobs/SkillListInput";
import { Button } from "@/components/ui/button";
import { errorFields, jobErrorKey } from "@/lib/jobs/errors";
import {
  EMPLOYMENT_TYPES,
  type JobInput,
  SENIORITIES,
} from "@/lib/jobs/jobsApi";
import {
  formFieldFor,
  formToJobInput,
  type JobForm as JobFormValues,
  jobFormSchema,
  jobToForm,
} from "@/lib/jobs/schemas";

type FieldName = keyof JobFormValues;

const LABEL: Record<FieldName, string> = {
  title: "jobs.fields.title",
  company_name: "jobs.fields.companyName",
  location: "jobs.fields.location",
  is_remote: "jobs.fields.isRemote",
  employment_type: "jobs.fields.employmentType",
  seniority: "jobs.fields.seniority",
  description: "jobs.fields.description",
  required_skills: "jobs.fields.requiredSkills",
  nice_to_have_skills: "jobs.fields.nice_to_have_skills",
  salary_min: "jobs.fields.salaryMin",
  salary_max: "jobs.fields.salaryMax",
  salary_currency: "jobs.fields.salaryCurrency",
  application_link: "jobs.fields.applicationLink",
  expiry_date: "jobs.fields.expiryDate",
};

const inputClass =
  "h-9 w-full rounded-lg border border-input bg-background px-3 text-start outline-none focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive";

interface JobFormProps {
  initial?: JobInput | null;
  submitLabel: string;
  onSubmit: (body: JobInput) => Promise<unknown>;
}

/** Create and edit form for HL-posted and referral jobs; the server stays the authority. */
export function JobForm({ initial, submitLabel, onSubmit }: JobFormProps) {
  const { t } = useTranslation();
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<JobFormValues>({
    resolver: zodResolver(jobFormSchema),
    defaultValues: jobToForm(initial),
  });

  const submit = handleSubmit(async (values) => {
    try {
      await onSubmit(formToJobInput(values));
    } catch (error) {
      const fields = [
        ...new Set(
          errorFields(error)
            .map(formFieldFor)
            .filter((f): f is FieldName => f !== undefined),
        ),
      ];
      for (const field of fields) {
        setError(field, { message: "jobs.errors.validation" });
      }
      if (fields.length === 0) {
        setError("root", { message: jobErrorKey(error) });
      }
    }
  });

  const fieldProps = (name: FieldName) => {
    const error = errors[name]?.message;
    return {
      id: `job-${name}`,
      "aria-invalid": error ? true : undefined,
      "aria-describedby": error ? `job-${name}-error` : undefined,
    };
  };

  const field = (name: FieldName, control: ReactNode) => {
    const error = errors[name]?.message;
    return (
      <div className="flex flex-col gap-1">
        <label htmlFor={`job-${name}`} className="text-sm font-medium">
          {t(LABEL[name])}
        </label>
        {control}
        {error && (
          <p id={`job-${name}-error`} className="text-destructive text-sm">
            {t(error)}
          </p>
        )}
      </div>
    );
  };

  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-4">
      {field(
        "title",
        <input
          {...fieldProps("title")}
          dir="auto"
          className={inputClass}
          {...register("title")}
        />,
      )}
      {field(
        "company_name",
        <input
          {...fieldProps("company_name")}
          dir="auto"
          className={inputClass}
          {...register("company_name")}
        />,
      )}
      {field(
        "location",
        <input
          {...fieldProps("location")}
          dir="auto"
          className={inputClass}
          {...register("location")}
        />,
      )}
      <label className="flex items-center gap-2 text-sm font-medium">
        <input type="checkbox" id="job-is_remote" {...register("is_remote")} />
        {t(LABEL.is_remote)}
      </label>
      <div className="grid gap-4 sm:grid-cols-2">
        {field(
          "employment_type",
          <select
            {...fieldProps("employment_type")}
            className={inputClass}
            {...register("employment_type")}
          >
            {EMPLOYMENT_TYPES.map((value) => (
              <option key={value} value={value}>
                {t(`jobs.employmentType.${value}`)}
              </option>
            ))}
          </select>,
        )}
        {field(
          "seniority",
          <select
            {...fieldProps("seniority")}
            className={inputClass}
            {...register("seniority")}
          >
            {SENIORITIES.map((value) => (
              <option key={value} value={value}>
                {t(`jobs.seniority.${value}`)}
              </option>
            ))}
          </select>,
        )}
      </div>
      {field(
        "description",
        <textarea
          {...fieldProps("description")}
          dir="auto"
          rows={8}
          className="border-input bg-background focus-visible:ring-ring/50 aria-invalid:border-destructive w-full rounded-lg border px-3 py-2 text-start outline-none focus-visible:ring-3"
          {...register("description")}
        />,
      )}
      {field(
        "required_skills",
        <SkillListInput
          {...fieldProps("required_skills")}
          {...register("required_skills")}
        />,
      )}
      {field(
        "nice_to_have_skills",
        <SkillListInput
          {...fieldProps("nice_to_have_skills")}
          {...register("nice_to_have_skills")}
        />,
      )}
      <div className="grid gap-4 sm:grid-cols-3">
        {field(
          "salary_min",
          <input
            {...fieldProps("salary_min")}
            inputMode="numeric"
            dir="ltr"
            className={inputClass}
            {...register("salary_min")}
          />,
        )}
        {field(
          "salary_max",
          <input
            {...fieldProps("salary_max")}
            inputMode="numeric"
            dir="ltr"
            className={inputClass}
            {...register("salary_max")}
          />,
        )}
        {field(
          "salary_currency",
          <input
            {...fieldProps("salary_currency")}
            dir="ltr"
            maxLength={3}
            className={inputClass}
            {...register("salary_currency")}
          />,
        )}
      </div>
      {field(
        "application_link",
        <input
          {...fieldProps("application_link")}
          type="url"
          dir="ltr"
          className={inputClass}
          {...register("application_link")}
        />,
      )}
      {field(
        "expiry_date",
        <input
          {...fieldProps("expiry_date")}
          type="date"
          dir="ltr"
          className={inputClass}
          {...register("expiry_date")}
        />,
      )}
      {errors.root?.message ? (
        <p role="alert" className="text-destructive text-sm">
          {t(errors.root.message)}
        </p>
      ) : null}
      <Button type="submit" disabled={isSubmitting}>
        {submitLabel}
      </Button>
    </form>
  );
}
