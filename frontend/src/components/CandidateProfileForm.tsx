import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import {
  type CandidateProfile,
  errorBody,
} from "@/lib/candidates/candidatesApi";

const PHONE = /^\+?\d+$/;
const EMAIL = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const HTTP_URL = /^https?:\/\/\S+$/i;

/** Comma-separated text -> trimmed, non-empty entries. */
function splitList(value: string): string[] {
  return value
    .split(",")
    .map((entry) => entry.trim())
    .filter((entry) => entry.length > 0);
}

function listWithin(maxEntries: number, maxLength: number) {
  return (value: string) => {
    const entries = splitList(value);
    return (
      entries.length <= maxEntries &&
      entries.every((entry) => entry.length <= maxLength)
    );
  };
}

const err = (field: string) => `candidate.errors.${field}`;

// Mirrors the server bounds (Requirement 1.2, 1.3); the server re-validates.
const schema = z.object({
  full_name: z
    .string()
    .trim()
    .min(1, err("full_name"))
    .max(200, err("full_name")),
  contact_email: z
    .string()
    .trim()
    .max(254, err("contact_email"))
    .regex(EMAIL, err("contact_email")),
  phone_number: z
    .string()
    .trim()
    .min(7, err("phone_number"))
    .max(20, err("phone_number"))
    .regex(PHONE, err("phone_number")),
  location: z.string().trim().min(1, err("location")).max(100, err("location")),
  years_experience: z
    .number({ error: err("years_experience") })
    .int(err("years_experience"))
    .min(0, err("years_experience"))
    .max(60, err("years_experience")),
  desired_title: z.string().max(150, err("desired_title")),
  key_skills: z.string().refine(listWithin(50, 60), err("key_skills")),
  preferred_languages: z
    .string()
    .refine(listWithin(20, 60), err("preferred_languages")),
  profile_url: z
    .string()
    .trim()
    .max(2048, err("profile_url"))
    .refine((v) => v === "" || HTTP_URL.test(v), err("profile_url")),
  summary: z.string().max(2000, err("summary")),
});

type ProfileForm = z.infer<typeof schema>;
type FieldName = keyof ProfileForm;

const FIELDS: readonly FieldName[] = [
  "full_name",
  "contact_email",
  "phone_number",
  "location",
  "years_experience",
  "desired_title",
  "key_skills",
  "preferred_languages",
  "profile_url",
  "summary",
];
const REQUIRED = new Set<FieldName>([
  "full_name",
  "contact_email",
  "phone_number",
  "location",
  "years_experience",
]);
// Values typed in Latin script regardless of the UI direction.
const LTR_FIELDS = new Set<FieldName>([
  "contact_email",
  "phone_number",
  "profile_url",
]);

function toForm(profile?: CandidateProfile): ProfileForm {
  return {
    full_name: profile?.full_name ?? "",
    contact_email: profile?.contact_email ?? "",
    phone_number: profile?.phone_number ?? "",
    location: profile?.location ?? "",
    years_experience: profile?.years_experience ?? Number.NaN,
    desired_title: profile?.desired_title ?? "",
    key_skills: profile?.key_skills?.join(", ") ?? "",
    preferred_languages: profile?.preferred_languages?.join(", ") ?? "",
    profile_url: profile?.profile_url ?? "",
    summary: profile?.summary ?? "",
  };
}

function orNull(value: string): string | null {
  return value.trim() === "" ? null : value;
}

function toProfile(values: ProfileForm): CandidateProfile {
  const skills = splitList(values.key_skills);
  const languages = splitList(values.preferred_languages);
  return {
    full_name: values.full_name,
    contact_email: values.contact_email,
    phone_number: values.phone_number,
    location: values.location,
    years_experience: values.years_experience,
    desired_title: orNull(values.desired_title),
    key_skills: skills.length > 0 ? skills : null,
    preferred_languages: languages.length > 0 ? languages : null,
    profile_url: orNull(values.profile_url),
    summary: orNull(values.summary),
  };
}

const KNOWN_ERRORS = new Set([
  "already_registered",
  "cooling_period_active",
  "not_editable",
  "dependency_unavailable",
]);

const inputClass =
  "h-9 w-full rounded-lg border border-input bg-background px-3 text-start outline-none focus-visible:ring-3 focus-visible:ring-ring aria-invalid:border-destructive";

interface CandidateProfileFormProps {
  initial?: CandidateProfile;
  /** A name offered for a new profile, e.g. Google's display name (google-sign-in 3.7). */
  suggestedName?: string;
  submitLabel: string;
  submittingLabel: string;
  onSubmit: (profile: CandidateProfile) => Promise<unknown>;
}

export function CandidateProfileForm({
  initial,
  suggestedName,
  submitLabel,
  submittingLabel,
  onSubmit,
}: CandidateProfileFormProps) {
  const { t, i18n } = useTranslation();
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<ProfileForm>({
    resolver: zodResolver(schema),
    defaultValues: {
      ...toForm(initial),
      ...(!initial && suggestedName ? { full_name: suggestedName } : {}),
    },
  });

  const submit = handleSubmit(async (values) => {
    try {
      await onSubmit(toProfile(values));
    } catch (error) {
      const body = errorBody(error);
      const fields = (body?.fields ?? []).filter((f): f is FieldName =>
        (FIELDS as readonly string[]).includes(f),
      );
      for (const field of fields) {
        setError(field, { message: err(field) });
      }
      if (fields.length > 0) return;
      const code = body?.code;
      if (code === "cooling_period_active" && body?.earliest_permitted_at) {
        const date = new Intl.DateTimeFormat(i18n.language, {
          dateStyle: "long",
        }).format(new Date(body.earliest_permitted_at));
        setError("root", { message: t(err(code), { date }) });
      } else {
        setError("root", {
          message: t(
            code && KNOWN_ERRORS.has(code) ? err(code) : err("generic"),
          ),
        });
      }
    }
  });

  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-4">
      {FIELDS.map((name) => {
        const error = errors[name]?.message;
        const label = REQUIRED.has(name)
          ? t(`candidate.fields.${name}`)
          : `${t(`candidate.fields.${name}`)} ${t("candidate.optional")}`;
        const common = {
          id: name,
          "aria-invalid": error ? true : undefined,
          "aria-describedby": error ? `${name}-error` : undefined,
          dir: LTR_FIELDS.has(name) ? "ltr" : undefined,
        };
        return (
          <div key={name} className="flex flex-col gap-1.5">
            <label htmlFor={name} className="text-sm font-medium">
              {label}
            </label>
            {name === "summary" ? (
              <textarea
                {...common}
                rows={4}
                className={`${inputClass} h-auto py-2`}
                {...register(name)}
              />
            ) : name === "years_experience" ? (
              <input
                {...common}
                type="number"
                inputMode="numeric"
                min={0}
                max={60}
                className={inputClass}
                {...register(name, { valueAsNumber: true })}
              />
            ) : (
              <input
                {...common}
                type={name === "contact_email" ? "email" : "text"}
                className={inputClass}
                {...register(name)}
              />
            )}
            {(name === "key_skills" || name === "preferred_languages") && (
              <p className="text-muted-foreground text-xs">
                {t("candidate.listHint")}
              </p>
            )}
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
          {errors.root.message}
        </p>
      ) : null}
      <Button type="submit" disabled={isSubmitting}>
        {isSubmitting ? submittingLabel : submitLabel}
      </Button>
    </form>
  );
}
