export const REFERRER_JOBS_PATH = "/referrer/jobs";
export const REFERRER_JOB_NEW_PATH = "/referrer/jobs/new";
export const REFERRER_JOB_EDIT_ROUTE = "/referrer/jobs/:jobId/edit";

export const ADMIN_JOBS_PATH = "/admin/jobs";
export const ADMIN_JOB_NEW_PATH = "/admin/jobs/new";
export const ADMIN_JOB_ROUTE = "/admin/jobs/:jobId";
export const ADMIN_JOB_EDIT_ROUTE = "/admin/jobs/:jobId/edit";

export const CANDIDATE_JOBS_PATH = "/candidate/jobs";
export const CANDIDATE_JOB_ROUTE = "/candidate/jobs/:jobId";

export function referrerJobEditPath(jobId: string): string {
  return `/referrer/jobs/${jobId}/edit`;
}

export function adminJobPath(jobId: string): string {
  return `/admin/jobs/${jobId}`;
}

export function adminJobEditPath(jobId: string): string {
  return `/admin/jobs/${jobId}/edit`;
}

export function candidateJobPath(jobId: string): string {
  return `/candidate/jobs/${jobId}`;
}

/** The public job page a Visitor reaches from the board (public-job-board 2.5). */
export const PUBLIC_JOB_ROUTE = "/jobs/:jobId";

export function publicJobPath(jobId: string): string {
  return `/jobs/${jobId}`;
}
