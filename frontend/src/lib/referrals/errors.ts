import { errorBody } from "@/lib/candidates/candidatesApi";

/** The kind of a rejected request, each with its own localized message (12.13). */
const KEYS: Record<string, string> = {
  job_not_referral: "referrals.errors.jobNotReferral",
  job_not_open: "referrals.errors.jobNotOpen",
  referral_not_available: "referrals.errors.notAvailable",
  referral_request_active: "referrals.errors.alreadyActive",
  referral_request_answered: "referrals.errors.alreadyAnswered",
  transition_not_permitted: "referrals.errors.transitionNotPermitted",
  forbidden: "referrals.errors.forbidden",
  not_found: "referrals.errors.notFound",
  validation_error: "referrals.errors.validation",
  dependency_unavailable: "referrals.errors.dependencyUnavailable",
};

export function referralErrorCode(error: unknown): string | undefined {
  return errorBody(error)?.code;
}

/** The i18n key describing a failed referral request. */
export function referralErrorKey(error: unknown): string {
  const code = referralErrorCode(error);
  return (code && KEYS[code]) || "referrals.errors.generic";
}
