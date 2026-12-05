import {
  ADMIN_APPLICATION_ROUTE,
  ADMIN_APPLICATIONS_PATH,
  CANDIDATE_APPLICATIONS_PATH,
} from "@/lib/applications/paths";
import type { Role } from "@/lib/auth/authApi";
import { NOT_AUTHORIZED_PATH, SIGN_IN_PATH } from "@/lib/auth/navigation";
import {
  FORGOT_PASSWORD_PATH,
  GOOGLE_CALLBACK_PATH,
  GOOGLE_ROLE_PATH,
  REGISTER_PATH,
  RESET_PASSWORD_PATH,
  VERIFY_EMAIL_PATH,
} from "@/lib/auth/paths";
import {
  ADMIN_CANDIDATE_FILE_ROUTE,
  ADMIN_CANDIDATE_ROUTE,
  ADMIN_CANDIDATES_PATH,
  ADMIN_DELETION_REQUESTS_PATH,
  ADMIN_NEW_REGISTRATIONS_PATH,
  ADMIN_REVIEW_QUEUE_PATH,
  CANDIDATE_CV_PATH,
  CANDIDATE_FILE_PATH,
  CANDIDATE_PROFILE_PATH,
  CANDIDATE_REGISTER_PATH,
} from "@/lib/candidates/paths";
import {
  ADMIN_EXTERNAL_COMPANY_NEW_PATH,
  ADMIN_EXTERNAL_COMPANY_ROUTE,
  ADMIN_EXTERNAL_JOBS_PATH,
  ADMIN_EXTERNAL_REVIEW_ITEM_ROUTE,
  ADMIN_EXTERNAL_REVIEW_PATH,
  ADMIN_EXTERNAL_RUNS_PATH,
} from "@/lib/externalJobs/paths";
import { ADMIN_SKILLS_PATH, CANDIDATE_SKILLS_PATH } from "@/lib/insights/paths";
import {
  ADMIN_ANALYTICS_PATH,
  ADMIN_JOBS_OVERVIEW_PATH,
  ADMIN_PIPELINE_PATH,
} from "@/lib/dashboard/paths";
import {
  ADMIN_JOB_EDIT_ROUTE,
  ADMIN_JOB_NEW_PATH,
  ADMIN_JOB_ROUTE,
  ADMIN_JOBS_PATH,
  CANDIDATE_JOB_ROUTE,
  CANDIDATE_JOBS_PATH,
  PUBLIC_JOB_ROUTE,
  REFERRER_JOB_EDIT_ROUTE,
  REFERRER_JOB_NEW_PATH,
  REFERRER_JOBS_PATH,
} from "@/lib/jobs/paths";
import { JOB_ALERT_STOP_PATH } from "@/lib/jobAlerts/paths";
import {
  ADMIN_JOB_RANKING_ROUTE,
  ADMIN_SEARCH_PATH,
  CANDIDATE_MATCHES_PATH,
} from "@/lib/matching/paths";
import {
  ADMIN_REFERRAL_ROUTE,
  ADMIN_REFERRALS_PATH,
  CANDIDATE_REFERRAL_ROUTE,
  CANDIDATE_REFERRALS_PATH,
  REFERRER_REFERRAL_ROUTE,
  REFERRER_REFERRALS_PATH,
} from "@/lib/referrals/paths";
import {
  ADMIN_REFERRERS_PATH,
  REFERRER_PROFILE_PATH,
} from "@/lib/referrers/paths";
import {
  ADMIN_SCHEDULING_PATH,
  CANDIDATE_SCHEDULING_PATH,
} from "@/lib/scheduling/paths";
import {
  ADMIN_CANDIDATE_THREAD_ROUTE,
  ADMIN_REFERRER_ACCOUNT_ROUTE,
  ADMIN_REFERRER_THREAD_ROUTE,
  CANDIDATE_THREAD_ROUTE,
  CANDIDATE_THREADS_PATH,
  REFERRER_THREAD_ROUTE,
  REFERRER_THREADS_PATH,
} from "@/lib/threads/paths";

/** "public": no session needed; "any": any signed-in Role; else the listed Roles. */
export type AccessRule = "public" | "any" | readonly Role[];

/**
 * One route of the Frontend (design 3.1, 4.1). The route `path` is its id:
 * `parent` names the parent route's path, and the Page_Audit refers to routes
 * by path. Elements live in `App.tsx` so this module imports no page.
 */
export interface AppRoute {
  path: string;
  access: AccessRule;
  titleKey: string;
  /** Path of the parent route (breadcrumbs, current navigation entry). */
  parent?: string;
  /** Navigation entry this route is the destination of. */
  navId?: string;
}

export const HOME_PATH = "/";
/** Candidate and Referrer landing page (design 3.7). */
export const ROLE_HOME_PATH = "/home";
export const ACCOUNT_PATH = "/account";
export const ADMIN_HOME_PATH = "/admin";

const CANDIDATE = ["Candidate"] as const;
const REFERRER = ["Referrer"] as const;
const ADMIN = ["HL_Admin"] as const;

export const ROUTES: readonly AppRoute[] = [
  { path: HOME_PATH, access: "public", titleKey: "pageTitles.landing" },
  { path: SIGN_IN_PATH, access: "public", titleKey: "pageTitles.signIn" },
  { path: REGISTER_PATH, access: "public", titleKey: "pageTitles.register" },
  {
    path: VERIFY_EMAIL_PATH,
    access: "public",
    titleKey: "pageTitles.verifyEmail",
  },
  {
    path: FORGOT_PASSWORD_PATH,
    access: "public",
    titleKey: "pageTitles.forgotPassword",
  },
  {
    path: RESET_PASSWORD_PATH,
    access: "public",
    titleKey: "pageTitles.resetPassword",
  },
  {
    path: GOOGLE_CALLBACK_PATH,
    access: "public",
    titleKey: "pageTitles.googleCallback",
  },
  {
    path: GOOGLE_ROLE_PATH,
    access: "public",
    titleKey: "pageTitles.googleRole",
  },
  {
    path: PUBLIC_JOB_ROUTE,
    access: "public",
    titleKey: "pageTitles.publicJob",
  },
  {
    // job-alerts 4.2: the Stop_Link from every Job_Alert email; no sign-in.
    path: JOB_ALERT_STOP_PATH,
    access: "public",
    titleKey: "pageTitles.jobAlertStop",
  },
  { path: ACCOUNT_PATH, access: "any", titleKey: "pageTitles.account" },
  {
    path: ROLE_HOME_PATH,
    // HL_Admin is redirected to the admin home (design 3.7).
    access: "any",
    titleKey: "pageTitles.roleHome",
    navId: "home",
  },
  {
    path: NOT_AUTHORIZED_PATH,
    access: "any",
    titleKey: "pageTitles.notAuthorized",
  },

  // Candidate
  {
    path: CANDIDATE_REGISTER_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateRegister",
    navId: "candidate.profile",
  },
  {
    path: CANDIDATE_PROFILE_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateProfile",
    navId: "candidate.profile",
  },
  {
    path: CANDIDATE_CV_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateCv",
    navId: "candidate.cv",
  },
  {
    path: CANDIDATE_SCHEDULING_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateScheduling",
    navId: "candidate.scheduling",
  },
  {
    path: CANDIDATE_FILE_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateFile",
    navId: "candidate.file",
  },
  {
    path: CANDIDATE_THREADS_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateThreads",
    navId: "candidate.threads",
  },
  {
    path: CANDIDATE_THREAD_ROUTE,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateThread",
    parent: CANDIDATE_THREADS_PATH,
  },
  {
    path: CANDIDATE_MATCHES_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateMatches",
    navId: "candidate.matches",
  },
  {
    path: CANDIDATE_SKILLS_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateSkills",
    navId: "candidate.skills",
  },
  {
    path: CANDIDATE_JOBS_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateJobs",
    navId: "candidate.jobs",
  },
  {
    path: CANDIDATE_JOB_ROUTE,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateJob",
    parent: CANDIDATE_JOBS_PATH,
  },
  {
    path: CANDIDATE_APPLICATIONS_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateApplications",
    navId: "candidate.applications",
  },
  {
    path: CANDIDATE_REFERRALS_PATH,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateReferrals",
    navId: "candidate.referrals",
  },
  {
    path: CANDIDATE_REFERRAL_ROUTE,
    access: CANDIDATE,
    titleKey: "pageTitles.candidateReferral",
    parent: CANDIDATE_REFERRALS_PATH,
  },

  // Referrer
  {
    path: REFERRER_PROFILE_PATH,
    access: REFERRER,
    titleKey: "pageTitles.referrerProfile",
    navId: "referrer.profile",
  },
  {
    path: REFERRER_JOBS_PATH,
    access: REFERRER,
    titleKey: "pageTitles.referrerJobs",
    navId: "referrer.jobs",
  },
  {
    path: REFERRER_REFERRALS_PATH,
    access: REFERRER,
    titleKey: "pageTitles.referrerReferrals",
    navId: "referrer.referrals",
  },
  {
    path: REFERRER_REFERRAL_ROUTE,
    access: REFERRER,
    titleKey: "pageTitles.referrerReferral",
    parent: REFERRER_REFERRALS_PATH,
  },
  {
    path: REFERRER_JOB_NEW_PATH,
    access: REFERRER,
    titleKey: "pageTitles.referrerJobNew",
    parent: REFERRER_JOBS_PATH,
  },
  {
    path: REFERRER_JOB_EDIT_ROUTE,
    access: REFERRER,
    titleKey: "pageTitles.referrerJobEdit",
    parent: REFERRER_JOBS_PATH,
  },
  {
    path: REFERRER_THREADS_PATH,
    access: REFERRER,
    titleKey: "pageTitles.referrerThreads",
    navId: "referrer.threads",
  },
  {
    path: REFERRER_THREAD_ROUTE,
    access: REFERRER,
    titleKey: "pageTitles.referrerThread",
    parent: REFERRER_THREADS_PATH,
  },

  // HL_Admin
  {
    path: ADMIN_HOME_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminHome",
    navId: "admin.home",
  },
  {
    path: ADMIN_NEW_REGISTRATIONS_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminNewRegistrations",
    navId: "admin.new-registrations",
  },
  {
    path: ADMIN_REVIEW_QUEUE_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminReview",
    navId: "admin.review",
  },
  {
    path: ADMIN_CANDIDATES_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminCandidates",
    navId: "admin.candidates",
  },
  {
    path: ADMIN_SCHEDULING_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminScheduling",
    navId: "admin.scheduling",
  },
  {
    path: ADMIN_PIPELINE_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminPipeline",
    navId: "admin.pipeline",
  },
  {
    path: ADMIN_JOBS_OVERVIEW_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminJobsOverview",
    navId: "admin.jobs-overview",
  },
  {
    path: ADMIN_ANALYTICS_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminAnalytics",
    navId: "admin.analytics",
  },
  {
    path: ADMIN_CANDIDATE_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminCandidate",
    parent: ADMIN_CANDIDATES_PATH,
  },
  {
    path: ADMIN_CANDIDATE_FILE_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminCandidateFile",
    parent: ADMIN_CANDIDATE_ROUTE,
  },
  {
    path: ADMIN_CANDIDATE_THREAD_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminCandidateThread",
    parent: ADMIN_CANDIDATE_FILE_ROUTE,
  },
  {
    path: ADMIN_REFERRERS_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminReferrers",
    navId: "admin.referrers",
  },
  {
    path: ADMIN_REFERRER_ACCOUNT_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminReferrer",
    parent: ADMIN_REFERRERS_PATH,
  },
  {
    path: ADMIN_REFERRER_THREAD_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminReferrerThread",
    parent: ADMIN_REFERRER_ACCOUNT_ROUTE,
  },
  {
    path: ADMIN_DELETION_REQUESTS_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminDeletionRequests",
    navId: "admin.deletion-requests",
  },
  {
    path: ADMIN_SEARCH_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminSearch",
    navId: "admin.search",
  },
  {
    path: ADMIN_SKILLS_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminSkills",
    navId: "admin.skills",
  },
  {
    path: ADMIN_JOBS_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminJobs",
    navId: "admin.jobs",
  },
  {
    path: ADMIN_JOB_NEW_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminJobNew",
    parent: ADMIN_JOBS_PATH,
  },
  {
    path: ADMIN_JOB_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminJob",
    parent: ADMIN_JOBS_PATH,
  },
  {
    path: ADMIN_JOB_EDIT_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminJobEdit",
    parent: ADMIN_JOB_ROUTE,
  },
  {
    path: ADMIN_JOB_RANKING_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminJobRanking",
    parent: ADMIN_JOB_ROUTE,
  },
  // external-job-feed 17.3: HL_Admin only, like every /admin route.
  {
    path: ADMIN_EXTERNAL_JOBS_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminExternalJobs",
    navId: "admin.external-jobs",
  },
  {
    path: ADMIN_EXTERNAL_COMPANY_NEW_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminExternalCompanyNew",
    parent: ADMIN_EXTERNAL_JOBS_PATH,
  },
  {
    path: ADMIN_EXTERNAL_COMPANY_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminExternalCompany",
    parent: ADMIN_EXTERNAL_JOBS_PATH,
  },
  {
    path: ADMIN_EXTERNAL_RUNS_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminExternalRuns",
    parent: ADMIN_EXTERNAL_JOBS_PATH,
  },
  {
    path: ADMIN_EXTERNAL_REVIEW_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminExternalReview",
    parent: ADMIN_EXTERNAL_JOBS_PATH,
  },
  {
    path: ADMIN_EXTERNAL_REVIEW_ITEM_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminExternalReviewItem",
    parent: ADMIN_EXTERNAL_REVIEW_PATH,
  },
  {
    path: ADMIN_APPLICATIONS_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminApplications",
    navId: "admin.applications",
  },
  {
    path: ADMIN_APPLICATION_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminApplication",
    parent: ADMIN_APPLICATIONS_PATH,
  },
  {
    path: ADMIN_REFERRALS_PATH,
    access: ADMIN,
    titleKey: "pageTitles.adminReferrals",
    navId: "admin.referrals",
  },
  {
    path: ADMIN_REFERRAL_ROUTE,
    access: ADMIN,
    titleKey: "pageTitles.adminReferral",
    parent: ADMIN_REFERRALS_PATH,
  },
];

export function routeByPath(path: string): AppRoute | undefined {
  return ROUTES.find((route) => route.path === path);
}
