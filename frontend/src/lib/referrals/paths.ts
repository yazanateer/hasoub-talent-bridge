/** Routes of the referral-requests pages (referral-requests design, Frontend). */
export const CANDIDATE_REFERRALS_PATH = "/candidate/referral-requests";
export const CANDIDATE_REFERRAL_ROUTE =
  "/candidate/referral-requests/:requestId";
export const ADMIN_REFERRALS_PATH = "/admin/referral-requests";
export const ADMIN_REFERRAL_ROUTE = "/admin/referral-requests/:requestId";
export const REFERRER_REFERRALS_PATH = "/referrer/referral-requests";
export const REFERRER_REFERRAL_ROUTE = "/referrer/referral-requests/:requestId";

export function candidateReferralPath(requestId: string): string {
  return `${CANDIDATE_REFERRALS_PATH}/${requestId}`;
}

export function adminReferralPath(requestId: string): string {
  return `${ADMIN_REFERRALS_PATH}/${requestId}`;
}

export function referrerReferralPath(requestId: string): string {
  return `${REFERRER_REFERRALS_PATH}/${requestId}`;
}
