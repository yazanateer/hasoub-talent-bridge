import { errorBody } from "@/lib/candidates/candidatesApi";

const KEYS: Record<string, string> = {
  job_not_open: "applications.errors.jobNotOpen",
  apply_not_available: "applications.errors.applyNotAvailable",
  transition_not_permitted: "applications.errors.transitionNotPermitted",
  not_found: "applications.errors.notFound",
  dependency_unavailable: "applications.errors.dependencyUnavailable",
};

/** The server error ``code``, if the error carries the envelope. */
export function applicationErrorCode(error: unknown): string | undefined {
  return errorBody(error)?.code;
}

/** The i18n key describing a failed application request. */
export function applicationErrorKey(error: unknown): string {
  const code = applicationErrorCode(error);
  return (code && KEYS[code]) || "applications.errors.generic";
}

/** A 409: the application moved on the server, so the shown status is stale. */
export function isConflict(error: unknown): boolean {
  const code = applicationErrorCode(error);
  return code === "transition_not_permitted" || code === "job_not_open";
}
