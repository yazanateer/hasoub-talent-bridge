import { errorBody } from "@/lib/candidates/candidatesApi";

export const ERROR_CATEGORIES = [
  "validation",
  "conflict",
  "dependency_unavailable",
  "generic",
] as const;
export type SchedulingErrorCategory = (typeof ERROR_CATEGORIES)[number];

const VALIDATION_CODES = new Set(["validation_error", "slot_not_in_proposal"]);
const CONFLICT_CODES = new Set([
  "conflict",
  "transition_not_permitted",
  "scheduling_request_exists",
  "scheduling_request_status_conflict",
  "counter_proposal_exists",
  "slot_unavailable",
  "meeting_not_started",
  "meeting_not_cancellable",
  "meeting_not_reschedulable",
  "outcome_exists",
]);

export function schedulingErrorCategory(
  error: unknown,
): SchedulingErrorCategory {
  const code = errorBody(error)?.code;
  if (code && VALIDATION_CODES.has(code)) return "validation";
  if (code && CONFLICT_CODES.has(code)) return "conflict";
  if (code === "dependency_unavailable") return "dependency_unavailable";
  return "generic";
}

/** The i18n key describing a failed scheduling request, by error category (14.7). */
export function schedulingErrorKey(error: unknown): string {
  return `scheduling.errors.${schedulingErrorCategory(error)}`;
}
