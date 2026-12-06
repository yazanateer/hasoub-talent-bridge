import type { LifecycleState } from "@/lib/candidates/candidatesApi";

export type NextStep = "register" | "cv" | "scheduling" | "wait";

export interface NextStepInput {
  hasRecord: boolean;
  cvConfirmed: boolean;
  lifecycle: LifecycleState | null;
}

/**
 * The single next step for a candidate who cannot yet apply or request a
 * referral, in order of the first unmet item: register, confirm a CV, book
 * the one-on-one, then wait for HL.
 *
 * - no candidate record -> "register"
 * - CV not confirmed -> "cv"
 * - Registered or Under_Review -> "scheduling". Note that a Registered record
 *   is not yet bookable (HL must move it to review first), so copy for this
 *   step must not promise that booking is open.
 * - One_on_One_Scheduled -> "wait"
 * - Any other state (Approved_Active, Placed, Declined) has no next step.
 *   Approved candidates are not shown this message; for the rest, "wait" is
 *   the safe fallback because nothing is actionable by the candidate.
 */
export function nextStep({
  hasRecord,
  cvConfirmed,
  lifecycle,
}: NextStepInput): NextStep {
  if (!hasRecord) return "register";
  if (!cvConfirmed) return "cv";
  if (lifecycle === "Registered" || lifecycle === "Under_Review")
    return "scheduling";
  return "wait";
}
