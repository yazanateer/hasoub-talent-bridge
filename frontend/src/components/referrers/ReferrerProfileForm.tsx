import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { errorFields, referrerErrorKey } from "@/lib/jobs/errors";
import {
  formToReferrerProfile,
  type ReferrerProfileForm as ProfileForm,
  referrerProfileSchema,
  referrerProfileToForm,
} from "@/lib/jobs/schemas";
import type { ReferrerProfileInput } from "@/lib/referrers/referrersApi";

type FieldName = keyof ProfileForm;

const FIELDS: readonly { name: FieldName; label: string }[] = [
  { name: "full_name", label: "referrer.profile.fullName" },
  { name: "company_name", label: "referrer.profile.companyName" },
  { name: "job_title", label: "referrer.profile.jobTitle" },
  { name: "profile_url", label: "referrer.profile.profileUrl" },
];

const inputClass =
  "h-9 w-full rounded-lg border border-input bg-background px-3 text-start outline-none focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive";

interface ReferrerProfileFormProps {
  initial?: ReferrerProfileInput | null;
  submitLabel: string;
  onSubmit: (body: ReferrerProfileInput) => Promise<unknown>;
}

export function ReferrerProfileForm({
  initial,
  submitLabel,
  onSubmit,
}: ReferrerProfileFormProps) {
  const { t } = useTranslation();
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<ProfileForm>({
    resolver: zodResolver(referrerProfileSchema),
    defaultValues: referrerProfileToForm(initial),
  });

  const submit = handleSubmit(async (values) => {
    try {
      await onSubmit(formToReferrerProfile(values));
    } catch (error) {
      // Field errors from the server's `fields` array render beside the inputs.
      const fields = errorFields(error).filter((f): f is FieldName =>
        FIELDS.some((field) => field.name === f),
      );
      for (const field of fields) {
        setError(field, { message: "referrer.errors.validation" });
      }
      if (fields.length === 0) {
        setError("root", { message: referrerErrorKey(error) });
      }
    }
  });

  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-4">
      {FIELDS.map(({ name, label }) => {
        const error = errors[name]?.message;
        return (
          <div key={name} className="flex flex-col gap-1">
            <label htmlFor={name} className="text-sm font-medium">
              {t(label)}
            </label>
            <input
              id={name}
              type={name === "profile_url" ? "url" : "text"}
              dir={name === "profile_url" ? "ltr" : "auto"}
              aria-invalid={error ? true : undefined}
              aria-describedby={error ? `${name}-error` : undefined}
              className={inputClass}
              {...register(name)}
            />
            {error && (
              <p id={`${name}-error`} className="text-destructive text-sm">
                {t(error)}
              </p>
            )}
          </div>
        );
      })}
      {errors.root?.message ? (
        <p role="alert" className="text-destructive text-sm">
          {t(errors.root.message)}
        </p>
      ) : null}
      <Button type="submit" disabled={isSubmitting}>
        {isSubmitting ? t("referrer.profile.saving") : submitLabel}
      </Button>
    </form>
  );
}
