export const CANDIDATE_MATCHES_PATH = "/candidate/matches";
export const ADMIN_SEARCH_PATH = "/admin/search";
export const ADMIN_JOB_RANKING_ROUTE = "/admin/jobs/:jobId/ranking";

export function adminJobRankingPath(jobId: string): string {
  return `/admin/jobs/${jobId}/ranking`;
}
