import { errorBody } from "@/lib/candidates/candidatesApi";

const CODES = new Set([
  "forbidden",
  "not_found",
  "conflict",
  "duplicate_flag_confirmation_required",
  "ingestion_in_progress",
  "review_item_expired",
  "dependency_unavailable",
]);

/** The i18n key describing a failed external-job-feed request (20.7, 23.8, 24.8). */
export function externalJobErrorKey(error: unknown): string {
  const code = errorBody(error)?.code;
  if (code === "validation_error") return "externalJobs.errors.validation";
  return code && CODES.has(code)
    ? `externalJobs.errors.${code}`
    : "externalJobs.errors.generic";
}

/** The status a 409 names: a Review_Status, or the active run's id (6.5, 16.9). */
export function conflictStatus(error: unknown): string | undefined {
  return errorBody(error)?.current_status;
}

/** Every offending field named by a 422 envelope. */
export function externalJobErrorFields(error: unknown): string[] {
  return errorBody(error)?.fields ?? [];
}
