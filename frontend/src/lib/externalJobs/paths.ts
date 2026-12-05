/** HL_Admin External Jobs section (external-job-feed 17.3). */
export const ADMIN_EXTERNAL_JOBS_PATH = "/admin/external-jobs";
export const ADMIN_EXTERNAL_COMPANY_NEW_PATH =
  "/admin/external-jobs/companies/new";
export const ADMIN_EXTERNAL_COMPANY_ROUTE =
  "/admin/external-jobs/companies/:companyId";
export const ADMIN_EXTERNAL_RUNS_PATH = "/admin/external-jobs/runs";
export const ADMIN_EXTERNAL_REVIEW_PATH = "/admin/external-jobs/review";
export const ADMIN_EXTERNAL_REVIEW_ITEM_ROUTE =
  "/admin/external-jobs/review/:reviewItemId";

export function adminExternalCompanyPath(companyId: string): string {
  return `/admin/external-jobs/companies/${companyId}`;
}

export function adminExternalReviewItemPath(reviewItemId: string): string {
  return `/admin/external-jobs/review/${reviewItemId}`;
}
