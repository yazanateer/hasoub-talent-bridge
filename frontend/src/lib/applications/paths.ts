export const CANDIDATE_APPLICATIONS_PATH = "/candidate/applications";
export const ADMIN_APPLICATIONS_PATH = "/admin/applications";
export const ADMIN_APPLICATION_ROUTE = "/admin/applications/:applicationId";

export function adminApplicationPath(applicationId: string): string {
  return `/admin/applications/${applicationId}`;
}
