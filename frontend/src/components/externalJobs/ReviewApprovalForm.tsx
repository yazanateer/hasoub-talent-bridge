import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { inputClass, textareaClass } from "@/components/externalJobs/styles";
import {
  FormError,
  FormField,
  SubmitButton,
} from "@/components/patterns/FormField";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import type {
  ReviewApproveInput,
  ReviewItemDetail,
} from "@/lib/externalJobs/externalJobsApi";
import {
  EMPLOYMENT_TYPES,
  type EmploymentType,
  SENIORITIES,
  type Seniority,
} from "@/lib/jobs/jobsApi";

const REQUIRED = "externalJobs.form.required";
const INVALID = "externalJobs.errors.validation";
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const HTTP_URL = /^https?:\/\/\S+$/i;

const TEXT_FIELDS = [
  "title",
  "company_name",
  "location",
  "description",
  "application_link",
  "expiry_date",
  "required_skills",
  "nice_to_have_skills",
] as const;

const baseSchema = z.object({
  title: z.string().trim().max(200, INVALID),
  company_name: z.string().trim().max(200, INVALID),
  location: z.string().trim().max(200, INVALID),
  is_remote: z.boolean(),
  employment_type: z.union([z.enum(EMPLOYMENT_TYPES), z.literal("")]),
  seniority: z.union([z.enum(SENIORITIES), z.literal("")]),
  description: z.string().trim().max(20000, INVALID),
  required_skills: z.string(),
  nice_to_have_skills: z.string(),
  application_link: z
    .string()
    .trim()
    .refine((v) => v === "" || HTTP_URL.test(v), INVALID),
  expiry_date: z
    .string()
    .trim()
    .refine((v) => v === "" || DATE.test(v), INVALID),
});
type ApproveForm = z.infer<typeof baseSchema>;
type FieldName = keyof ApproveForm;

/** Fields the Normalized_Job cannot fill are required inputs (15.6, 24.4). */
function approveSchema(needsValue: readonly string[]) {
  return baseSchema.superRefine((values, ctx) => {
    for (const name of needsValue) {
      if (name === "location" && (values.location !== "" || values.is_remote)) {
        continue;
      }
      if (name in values && values[name as FieldName] === "") {
        ctx.addIssue({ code: "custom", path: [name], message: REQUIRED });
      }
    }
  });
}

function skills(text: string): string[] {
  return text
    .split(/[\n,،]/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function formDefaults(item: ReviewItemDetail): ApproveForm {
  const job = item.normalized_job;
  const value = (name: keyof NonNullable<typeof job>) => {
    const field = job?.[name];
    return field && !Array.isArray(field) && typeof field === "object"
      ? (field.value ?? "")
      : "";
  };
  const list = (name: "skills" | "preferred_qualifications") =>
    (job?.[name] ?? [])
      .map((field) => field.value)
      .filter((v): v is string => Boolean(v))
      .join(", ");
  const employment = value("employment_type");
  const seniority = value("seniority");
  return {
    title: value("title"),
    company_name: value("company") || item.provenance.external_company,
    location: value("location"),
    is_remote: value("workplace_type") === "Remote",
    employment_type: (EMPLOYMENT_TYPES as readonly string[]).includes(
      employment,
    )
      ? (employment as EmploymentType)
      : "",
    seniority: (SENIORITIES as readonly string[]).includes(seniority)
      ? (seniority as Seniority)
      : "",
    description: value("description"),
    required_skills: list("skills"),
    nice_to_have_skills: "",
    application_link:
      item.provenance.apply_url ?? item.provenance.canonical_source_url,
    expiry_date: value("closing_date"),
  };
}

/** Only what the HL_Admin changed, plus every needs-value field; the server proposes the rest. */
function body(
  values: ApproveForm,
  dirty: Partial<Record<FieldName, unknown>>,
  needsValue: readonly string[],
): ReviewApproveInput {
  const out: ReviewApproveInput = {};
  const send = (name: FieldName) =>
    Boolean(dirty[name]) || needsValue.includes(name);
  for (const name of TEXT_FIELDS) {
    if (!send(name) || values[name] === "") continue;
    if (name === "required_skills" || name === "nice_to_have_skills") {
      out[name] = skills(values[name]);
    } else {
      out[name] = values[name];
    }
  }
  if (send("is_remote")) out.is_remote = values.is_remote;
  if (send("employment_type") && values.employment_type !== "") {
    out.employment_type = values.employment_type;
  }
  if (send("seniority") && values.seniority !== "") {
    out.seniority = values.seniority;
  }
  return out;
}

const LABEL: Record<FieldName, string> = {
  title: "externalJobs.fields.title",
  company_name: "externalJobs.fields.company",
  location: "externalJobs.fields.location",
  is_remote: "externalJobs.fields.is_remote",
  employment_type: "externalJobs.fields.employment_type",
  seniority: "externalJobs.fields.seniority",
  description: "externalJobs.fields.description",
  required_skills: "externalJobs.fields.skills",
  nice_to_have_skills: "externalJobs.fields.nice_to_have_skills",
  application_link: "externalJobs.fields.apply_url",
  expiry_date: "externalJobs.fields.expiry_date",
};

/**
 * The approval form: editable Job fields, `needs_value` fields as required
 * inputs, and a confirmation when the item has a Duplicate_Flag (24.4, 24.5).
 * ``onApprove`` resolves false when the request failed; the input is kept.
 */
export function ReviewApprovalForm({
  item,
  pending,
  onApprove,
}: {
  item: ReviewItemDetail;
  pending: boolean;
  onApprove: (body: ReviewApproveInput) => Promise<boolean>;
}) {
  const { t } = useTranslation();
  const needsValue = item.needs_value;
  const hasDuplicate = item.duplicate_flags.length > 0;
  const [confirming, setConfirming] = useState<ReviewApproveInput | null>(null);
  const {
    register,
    handleSubmit,
    formState: { errors, dirtyFields },
  } = useForm<ApproveForm>({
    resolver: zodResolver(approveSchema(needsValue)),
    defaultValues: formDefaults(item),
  });

  const submit = handleSubmit(async (values) => {
    const payload = body(values, dirtyFields, needsValue);
    if (hasDuplicate) {
      setConfirming(payload);
      return;
    }
    await onApprove(payload);
  });

  const field = (name: FieldName) => {
    const error = errors[name]?.message;
    return {
      id: `approve-${name}`,
      label: t(LABEL[name]),
      required: needsValue.includes(name),
      helper: needsValue.includes(name)
        ? t("externalJobs.decision.needsValue")
        : undefined,
      error: error && t(error),
    };
  };

  return (
    <>
      <form
        noValidate
        onSubmit={submit}
        className="flex flex-col gap-4"
        aria-label={t("externalJobs.decision.approveForm")}
      >
        <FormField {...field("title")}>
          {(c) => (
            <input
              {...c}
              dir="auto"
              className={inputClass}
              {...register("title")}
            />
          )}
        </FormField>
        <FormField {...field("company_name")}>
          {(c) => (
            <input
              {...c}
              dir="auto"
              className={inputClass}
              {...register("company_name")}
            />
          )}
        </FormField>
        <FormField {...field("location")}>
          {(c) => (
            <input
              {...c}
              dir="auto"
              className={inputClass}
              {...register("location")}
            />
          )}
        </FormField>
        <label className="flex min-h-11 items-center gap-2 text-sm font-medium">
          <input
            type="checkbox"
            id="approve-is_remote"
            className="size-5"
            {...register("is_remote")}
          />
          {t(LABEL.is_remote)}
        </label>
        <FormField {...field("employment_type")}>
          {(c) => (
            <select
              {...c}
              className={inputClass}
              {...register("employment_type")}
            >
              <option value="">{t("externalJobs.decision.chooseValue")}</option>
              {EMPLOYMENT_TYPES.map((v) => (
                <option key={v} value={v}>
                  {t(`jobs.employmentType.${v}`)}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField {...field("seniority")}>
          {(c) => (
            <select {...c} className={inputClass} {...register("seniority")}>
              <option value="">{t("externalJobs.decision.chooseValue")}</option>
              {SENIORITIES.map((v) => (
                <option key={v} value={v}>
                  {t(`jobs.seniority.${v}`)}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField {...field("description")}>
          {(c) => (
            <textarea
              {...c}
              dir="auto"
              rows={6}
              className={textareaClass}
              {...register("description")}
            />
          )}
        </FormField>
        <FormField
          {...field("required_skills")}
          helper={t("externalJobs.decision.skillsHelp")}
        >
          {(c) => (
            <input
              {...c}
              dir="auto"
              className={inputClass}
              {...register("required_skills")}
            />
          )}
        </FormField>
        <FormField
          {...field("nice_to_have_skills")}
          helper={t("externalJobs.decision.skillsHelp")}
        >
          {(c) => (
            <input
              {...c}
              dir="auto"
              className={inputClass}
              {...register("nice_to_have_skills")}
            />
          )}
        </FormField>
        <FormField {...field("application_link")}>
          {(c) => (
            <input
              {...c}
              type="url"
              dir="ltr"
              className={inputClass}
              {...register("application_link")}
            />
          )}
        </FormField>
        <FormField
          {...field("expiry_date")}
          helper={t("externalJobs.decision.expiryHelp")}
        >
          {(c) => (
            <input
              {...c}
              type="date"
              dir="ltr"
              className={inputClass}
              {...register("expiry_date")}
            />
          )}
        </FormField>
        <FormError
          message={
            Object.keys(errors).length > 0 && t("externalJobs.form.fixErrors")
          }
        />
        <SubmitButton
          pending={pending}
          pendingLabel={t("externalJobs.form.saving")}
          className="min-h-11 w-full"
        >
          {t("externalJobs.decision.approve")}
        </SubmitButton>
      </form>
      <AlertDialog
        open={confirming !== null}
        onOpenChange={(open) => {
          if (!open) setConfirming(null);
        }}
      >
        <AlertDialogContent className="max-w-md! p-6">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-lg font-semibold">
              {t("externalJobs.decision.duplicateTitle")}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {t("externalJobs.decision.duplicateDescription", {
                count: item.duplicate_flags.length,
              })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter className="bg-card -mx-6 -mb-6">
            <AlertDialogCancel className="min-h-11">
              {t("common.cancel")}
            </AlertDialogCancel>
            <Button
              type="button"
              className="min-h-11"
              data-testid="confirm-duplicate"
              disabled={pending}
              onClick={() => {
                const payload = confirming;
                setConfirming(null);
                if (payload) {
                  void onApprove({ ...payload, confirm_duplicates: true });
                }
              }}
            >
              {t("externalJobs.decision.approveAnyway")}
            </Button>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  );
}
