/**
 * Stable thread routes per role (threads Requirement 24.10). The backend builds
 * the Thread_Link in notification emails from these same paths.
 */
export const CANDIDATE_THREAD_ROUTE = "/candidate/threads/:threadId";
export const ADMIN_CANDIDATE_THREAD_ROUTE =
  "/admin/candidates/:recordId/threads/:threadId";
export const REFERRER_THREADS_PATH = "/referrer/threads";
export const REFERRER_THREAD_ROUTE = "/referrer/threads/:threadId";
export const ADMIN_REFERRER_THREAD_ROUTE = "/admin/referrer-threads/:threadId";
export const ADMIN_REFERRER_ACCOUNT_ROUTE = "/admin/referrers/:accountId";

export function candidateThreadPath(threadId: string): string {
  return `/candidate/threads/${threadId}`;
}

export function adminCandidateThreadPath(
  recordId: string,
  threadId: string,
): string {
  return `/admin/candidates/${recordId}/threads/${threadId}`;
}

export function referrerThreadPath(threadId: string): string {
  return `/referrer/threads/${threadId}`;
}

export function adminReferrerThreadPath(threadId: string): string {
  return `/admin/referrer-threads/${threadId}`;
}

export function adminReferrerAccountPath(accountId: string): string {
  return `/admin/referrers/${accountId}`;
}

/** The Candidate's thread list (gap G4). */
export const CANDIDATE_THREADS_PATH = "/candidate/threads";
