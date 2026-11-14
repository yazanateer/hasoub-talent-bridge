import type { SalaryRange } from "@/lib/jobs/jobsApi";

/** A calendar date (YYYY-MM-DD) in the UI language, read as UTC. */
export function formatDate(value: string, language: string): string {
  return new Intl.DateTimeFormat(language, {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(new Date(value));
}

export function formatDateTime(value: string, language: string): string {
  return new Intl.DateTimeFormat(language, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(value));
}

/** "ILS 240,000 – 320,000": rendered inside a dir="ltr" span by callers. */
export function formatSalary(salary: SalaryRange, language: string): string {
  const number = new Intl.NumberFormat(language);
  return `${salary.currency} ${number.format(salary.minimum)} – ${number.format(salary.maximum)}`;
}
