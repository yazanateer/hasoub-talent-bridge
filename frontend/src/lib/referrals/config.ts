/**
 * Whether the "request a referral" entry is available, from
 * ``VITE_REFERRAL_REQUESTS_ENABLED``. Only the exact string "false" disables it;
 * unset, "true" or anything else means enabled.
 */
export function resolveReferralRequestsEnabled(
  raw: string | undefined,
): boolean {
  return raw !== "false";
}

/** The configured value, read once at build time. */
export const REFERRAL_REQUESTS_ENABLED: boolean =
  resolveReferralRequestsEnabled(
    import.meta.env.VITE_REFERRAL_REQUESTS_ENABLED,
  );
