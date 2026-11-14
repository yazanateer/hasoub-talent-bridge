import { errorBody } from "@/lib/candidates/candidatesApi";

const JOB_CODES = new Set([
  "forbidden",
  "referrer_not_approved",
  "browsing_not_available",
  "job_closed",
  "transition_not_permitted",
  "dependency_unavailable",
  "not_found",
]);

const REFERRER_CODES = new Set([
  "profile_exists",
  "profile_not_editable",
  "approval_transition_not_permitted",
  "dependency_unavailable",
]);

/** The server error ``code``, if the error carries the envelope. */
export function errorCode(error: unknown): string | undefined {
  return errorBody(error)?.code;
}

/** Every offending field named by a 422 envelope. */
export function errorFields(error: unknown): string[] {
  return errorBody(error)?.fields ?? [];
}

/** The i18n key describing a failed job request. */
export function jobErrorKey(error: unknown): string {
  const code = errorCode(error);
  if (code === "validation_error") return "jobs.errors.validation";
  return code && JOB_CODES.has(code)
    ? `jobs.errors.${code}`
    : "jobs.errors.generic";
}

/** The i18n key describing a failed referrer-profile or approval request. */
export function referrerErrorKey(error: unknown): string {
  const code = errorCode(error);
  if (code === "validation_error") return "referrer.errors.validation";
  return code && REFERRER_CODES.has(code)
    ? `referrer.errors.${code}`
    : "referrer.errors.generic";
}

/** A candidate browsing failure: not-yet-available (403) or retry (503) (18.5). */
export function browsingErrorKey(error: unknown): string {
  return errorCode(error) === "browsing_not_available"
    ? "jobs.candidate.notAvailable"
    : jobErrorKey(error);
}
