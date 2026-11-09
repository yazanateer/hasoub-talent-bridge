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
