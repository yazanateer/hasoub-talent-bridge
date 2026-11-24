export const CANDIDATE_REGISTER_PATH = "/candidate/register";
export const CANDIDATE_PROFILE_PATH = "/candidate/profile";
export const CANDIDATE_CV_PATH = "/candidate/cv";
export const ADMIN_REVIEW_QUEUE_PATH = "/admin/review";
export const ADMIN_DELETION_REQUESTS_PATH = "/admin/deletion-requests";
export const CANDIDATE_FILE_PATH = "/candidate/file";

export function adminCandidatePath(recordId: string): string {
  return `/admin/candidates/${recordId}`;
}

export function adminCandidateFilePath(recordId: string): string {
  return `/admin/candidates/${recordId}/file`;
}

export const ADMIN_CANDIDATE_ROUTE = "/admin/candidates/:recordId";
export const ADMIN_CANDIDATE_FILE_ROUTE = "/admin/candidates/:recordId/file";
export const ADMIN_NEW_REGISTRATIONS_PATH = "/admin/new-registrations";
export const ADMIN_CANDIDATES_PATH = "/admin/candidates";

/** Anchor of the scheduling panel on the admin record page (design 3.9). */
export const SCHEDULING_ANCHOR = "scheduling";
/** Anchor of the candidate thread panel on the admin file page (3.11). */
export const THREADS_ANCHOR = "threads";
