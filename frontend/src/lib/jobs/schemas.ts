import { z } from "zod";

import {
  EMPLOYMENT_TYPES,
  type JobCandidateRead,
  type JobInput,
  SENIORITIES,
} from "@/lib/jobs/jobsApi";
import type { ReferrerProfileInput } from "@/lib/referrers/referrersApi";

// Mirrors the server bounds; the server re-validates and stays the authority.
const HTTP_URL = /^https?:\/\/[^\s/?#]+[^\s]*$/i;
const CURRENCY = /^[A-Z]{3}$/;
const DATE = /^\d{4}-\d{2}-\d{2}$/;
const INTEGER = /^\d+$/;

const REFERRER_INVALID = "referrer.errors.validation";
const JOB_INVALID = "jobs.errors.validation";

export const MAX_SKILLS = 50;
export const MAX_SKILL_LENGTH = 60;

// -- Referrer profile -----------------------------------------------------------

export const referrerProfileSchema = z.object({
  full_name: z
    .string()
    .trim()
    .min(1, REFERRER_INVALID)
    .max(200, REFERRER_INVALID),
  company_name: z
    .string()
    .trim()
    .min(1, REFERRER_INVALID)
    .max(200, REFERRER_INVALID),
  job_title: z
    .string()
    .trim()
    .min(1, REFERRER_INVALID)
    .max(150, REFERRER_INVALID),
  profile_url: z
    .string()
    .trim()
    .max(2048, REFERRER_INVALID)
    .refine((v) => v === "" || HTTP_URL.test(v), REFERRER_INVALID),
});

export type ReferrerProfileForm = z.infer<typeof referrerProfileSchema>;

export function referrerProfileToForm(
  profile?: ReferrerProfileInput | null,
): ReferrerProfileForm {
  return {
    full_name: profile?.full_name ?? "",
    company_name: profile?.company_name ?? "",
    job_title: profile?.job_title ?? "",
    profile_url: profile?.profile_url ?? "",
  };
}

export function formToReferrerProfile(
  values: ReferrerProfileForm,
): ReferrerProfileInput {
  return {
    full_name: values.full_name,
    company_name: values.company_name,
    job_title: values.job_title,
    profile_url: values.profile_url.trim() === "" ? null : values.profile_url,
  };
}

// -- Job ------------------------------------------------------------------------

/** One skill per line: trimmed, empty lines dropped. */
export function parseSkills(text: string): string[] {
  return text
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line.length > 0);
}

function skillsValid(text: string): boolean {
  const skills = parseSkills(text);
  return (
    skills.length <= MAX_SKILLS &&
    skills.every((skill) => skill.length <= MAX_SKILL_LENGTH) &&
    new Set(skills.map((s) => s.toLowerCase())).size === skills.length
  );
}

export const jobFormSchema = z
  .object({
    title: z.string().trim().min(1, JOB_INVALID).max(200, JOB_INVALID),
    company_name: z.string().trim().min(1, JOB_INVALID).max(200, JOB_INVALID),
    location: z.string().trim().max(200, JOB_INVALID),
    is_remote: z.boolean(),
    employment_type: z.enum(EMPLOYMENT_TYPES, { error: JOB_INVALID }),
    seniority: z.enum(SENIORITIES, { error: JOB_INVALID }),
    description: z.string().trim().min(1, JOB_INVALID).max(10000, JOB_INVALID),
    required_skills: z.string().refine(skillsValid, JOB_INVALID),
    nice_to_have_skills: z.string().refine(skillsValid, JOB_INVALID),
    salary_min: z
      .string()
      .trim()
      .refine((v) => v === "" || INTEGER.test(v), JOB_INVALID),
    salary_max: z
      .string()
      .trim()
      .refine((v) => v === "" || INTEGER.test(v), JOB_INVALID),
    salary_currency: z
      .string()
      .trim()
      .refine((v) => v === "" || CURRENCY.test(v), JOB_INVALID),
    application_link: z
      .string()
      .trim()
      .max(2048, JOB_INVALID)
      .regex(HTTP_URL, JOB_INVALID),
    expiry_date: z.string().regex(DATE, JOB_INVALID),
  })
  .superRefine((values, ctx) => {
    if (values.location.trim() === "" && !values.is_remote) {
      ctx.addIssue({
        code: "custom",
        path: ["location"],
        message: JOB_INVALID,
      });
    }
    const salary = [
      values.salary_min,
      values.salary_max,
      values.salary_currency,
    ];
    const filled = salary.filter((v) => v.trim() !== "").length;
    if (filled !== 0 && filled !== 3) {
      ctx.addIssue({
        code: "custom",
        path: ["salary_min"],
        message: JOB_INVALID,
      });
    }
    if (filled === 3 && Number(values.salary_min) > Number(values.salary_max)) {
      ctx.addIssue({
        code: "custom",
        path: ["salary_max"],
        message: JOB_INVALID,
      });
    }
    const required = new Set(
      parseSkills(values.required_skills).map((s) => s.toLowerCase()),
    );
    if (
      parseSkills(values.nice_to_have_skills).some((s) =>
        required.has(s.toLowerCase()),
      )
    ) {
      ctx.addIssue({
        code: "custom",
        path: ["nice_to_have_skills"],
        message: JOB_INVALID,
      });
    }
  });

export type JobForm = z.infer<typeof jobFormSchema>;

export function jobToForm(job?: JobInput | JobCandidateRead | null): JobForm {
  return {
    title: job?.title ?? "",
    company_name: job?.company_name ?? "",
    location: job?.location ?? "",
    is_remote: job?.is_remote ?? false,
    employment_type: job?.employment_type ?? "Full_Time",
    seniority: job?.seniority ?? "Mid",
    description: job?.description ?? "",
    required_skills: job?.required_skills.join("\n") ?? "",
    nice_to_have_skills: job?.nice_to_have_skills.join("\n") ?? "",
    salary_min: job?.salary ? String(job.salary.minimum) : "",
    salary_max: job?.salary ? String(job.salary.maximum) : "",
    salary_currency: job?.salary?.currency ?? "",
    application_link: job?.application_link ?? "",
    expiry_date: job?.expiry_date ?? "",
  };
}

export function formToJobInput(values: JobForm): JobInput {
  const hasSalary = values.salary_min.trim() !== "";
  return {
    title: values.title,
    company_name: values.company_name,
    location: values.location,
    is_remote: values.is_remote,
    employment_type: values.employment_type,
    seniority: values.seniority,
    description: values.description,
    required_skills: parseSkills(values.required_skills),
    nice_to_have_skills: parseSkills(values.nice_to_have_skills),
    salary: hasSalary
      ? {
          minimum: Number(values.salary_min),
          maximum: Number(values.salary_max),
          currency: values.salary_currency.trim(),
        }
      : null,
    application_link: values.application_link,
    expiry_date: values.expiry_date,
  };
}

/** Server field names -> form field names (the salary object maps to its inputs). */
export function formFieldFor(serverField: string): keyof JobForm | undefined {
  if (serverField === "salary" || serverField === "minimum")
    return "salary_min";
  if (serverField === "maximum") return "salary_max";
  if (serverField === "currency") return "salary_currency";
  const known: readonly string[] = Object.keys(jobToForm());
  return known.includes(serverField)
    ? (serverField as keyof JobForm)
    : undefined;
}
