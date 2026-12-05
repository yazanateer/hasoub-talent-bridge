import type { ComponentType } from "react";
import { Route, Routes } from "react-router";

import { type AccessRule, ROUTES } from "@/lib/routes/routes";

import { AuthGate } from "@/components/AuthGate";
import { AuthNavigationBridge } from "@/components/AuthNavigationBridge";
import { AppShell } from "@/components/layout/AppShell";
import { PublicLayout } from "@/components/layout/PublicLayout";
import { RouteGuard } from "@/components/RouteGuard";
import AccountPage from "@/pages/AccountPage";
import AdminApplicationDetailPage from "@/pages/AdminApplicationDetailPage";
import AdminApplicationsPage from "@/pages/AdminApplicationsPage";
import AdminReferralRequestDetailPage from "@/pages/AdminReferralRequestDetailPage";
import AdminReferralRequestsPage from "@/pages/AdminReferralRequestsPage";
import AdminCandidateFilePage from "@/pages/AdminCandidateFilePage";
import AdminCandidateRecordPage from "@/pages/AdminCandidateRecordPage";
import AdminCandidateThreadPage from "@/pages/AdminCandidateThreadPage";
import AdminDeletionRequestsPage from "@/pages/AdminDeletionRequestsPage";
import AdminJobDetailPage from "@/pages/AdminJobDetailPage";
import AdminExternalCompaniesPage from "@/pages/AdminExternalCompaniesPage";
import AdminExternalIngestionRunsPage from "@/pages/AdminExternalIngestionRunsPage";
import AdminExternalReviewDetailPage from "@/pages/AdminExternalReviewDetailPage";
import AdminExternalReviewQueuePage from "@/pages/AdminExternalReviewQueuePage";
import AdminExternalSourceFormPage from "@/pages/AdminExternalSourceFormPage";
import AdminJobFormPage from "@/pages/AdminJobFormPage";
import AdminJobRankingPage from "@/pages/AdminJobRankingPage";
import AdminJobsPage from "@/pages/AdminJobsPage";
import AdminCandidatesPage from "@/pages/AdminCandidatesPage";
import AdminNewRegistrationsPage from "@/pages/AdminNewRegistrationsPage";
import AdminAnalyticsPage from "@/pages/AdminAnalyticsPage";
import AdminJobsOverviewPage from "@/pages/AdminJobsOverviewPage";
import AdminPage from "@/pages/AdminPage";
import AdminPipelinePage from "@/pages/AdminPipelinePage";
import AdminReferrerAccountPage from "@/pages/AdminReferrerAccountPage";
import AdminReferrerQueuePage from "@/pages/AdminReferrerQueuePage";
import AdminReferrerThreadPage from "@/pages/AdminReferrerThreadPage";
import AdminReviewQueuePage from "@/pages/AdminReviewQueuePage";
import AdminSchedulingPage from "@/pages/AdminSchedulingPage";
import AdminSearchPage from "@/pages/AdminSearchPage";
import CandidateApplicationsPage from "@/pages/CandidateApplicationsPage";
import CandidateReferralRequestDetailPage from "@/pages/CandidateReferralRequestDetailPage";
import CandidateReferralRequestsPage from "@/pages/CandidateReferralRequestsPage";
import CandidateCvPage from "@/pages/CandidateCvPage";
import CandidateFilePage from "@/pages/CandidateFilePage";
import CandidateJobDetailPage from "@/pages/CandidateJobDetailPage";
import CandidateJobsPage from "@/pages/CandidateJobsPage";
import CandidateMatchesPage from "@/pages/CandidateMatchesPage";
import CandidateSkillInsightsPage from "@/pages/CandidateSkillInsightsPage";
import AdminSkillInsightsPage from "@/pages/AdminSkillInsightsPage";
import CandidateProfilePage from "@/pages/CandidateProfilePage";
import CandidateRegistrationPage from "@/pages/CandidateRegistrationPage";
import CandidateSchedulingPage from "@/pages/CandidateSchedulingPage";
import CandidateThreadPage from "@/pages/CandidateThreadPage";
import CandidateThreadsPage from "@/pages/CandidateThreadsPage";
import HomePage from "@/pages/HomePage";
import PublicJobPage from "@/pages/PublicJobPage";
import JobAlertStopPage from "@/pages/JobAlertStopPage";
import NotAuthorizedPage from "@/pages/NotAuthorizedPage";
import NotFoundRoute from "@/pages/NotFoundPage";
import RoleHomePage from "@/pages/RoleHomePage";
import ReferrerJobFormPage from "@/pages/ReferrerJobFormPage";
import ReferrerJobsPage from "@/pages/ReferrerJobsPage";
import ReferrerReferralRequestDetailPage from "@/pages/ReferrerReferralRequestDetailPage";
import ReferrerReferralRequestsPage from "@/pages/ReferrerReferralRequestsPage";
import ReferrerProfilePage from "@/pages/ReferrerProfilePage";
import ReferrerThreadPage from "@/pages/ReferrerThreadPage";
import ReferrerThreadsPage from "@/pages/ReferrerThreadsPage";
import ForgotPasswordPage from "@/pages/ForgotPasswordPage";
import GoogleCallbackPage from "@/pages/GoogleCallbackPage";
import GoogleRolePage from "@/pages/GoogleRolePage";
import RegisterPage from "@/pages/RegisterPage";
import ResetPasswordPage from "@/pages/ResetPasswordPage";
import VerifyEmailPage from "@/pages/VerifyEmailPage";
import SignInPage from "@/pages/SignInPage";

/** The page rendered for each route of the route table (`lib/routes/routes.ts`). */
const ELEMENTS: Record<string, ComponentType> = {
  "/": HomePage,
  "/sign-in": SignInPage,
  "/register": RegisterPage,
  "/verify-email": VerifyEmailPage,
  "/forgot-password": ForgotPasswordPage,
  "/reset-password": ResetPasswordPage,
  "/auth/google/callback": GoogleCallbackPage,
  "/auth/google/role": GoogleRolePage,
  "/jobs/:jobId": PublicJobPage,
  "/job-alerts/stop": JobAlertStopPage,
  "/account": AccountPage,
  "/home": RoleHomePage,
  "/not-authorized": NotAuthorizedPage,
  "/candidate/register": CandidateRegistrationPage,
  "/candidate/profile": CandidateProfilePage,
  "/candidate/cv": CandidateCvPage,
  "/candidate/scheduling": CandidateSchedulingPage,
  "/candidate/file": CandidateFilePage,
  "/candidate/threads": CandidateThreadsPage,
  "/candidate/threads/:threadId": CandidateThreadPage,
  "/candidate/matches": CandidateMatchesPage,
  "/candidate/skills": CandidateSkillInsightsPage,
  "/candidate/jobs": CandidateJobsPage,
  "/candidate/jobs/:jobId": CandidateJobDetailPage,
  "/candidate/applications": CandidateApplicationsPage,
  "/candidate/referral-requests": CandidateReferralRequestsPage,
  "/candidate/referral-requests/:requestId": CandidateReferralRequestDetailPage,
  "/referrer/profile": ReferrerProfilePage,
  "/referrer/jobs": ReferrerJobsPage,
  "/referrer/jobs/new": ReferrerJobFormPage,
  "/referrer/jobs/:jobId/edit": ReferrerJobFormPage,
  "/referrer/referral-requests": ReferrerReferralRequestsPage,
  "/referrer/referral-requests/:requestId": ReferrerReferralRequestDetailPage,
  "/referrer/threads": ReferrerThreadsPage,
  "/referrer/threads/:threadId": ReferrerThreadPage,
  "/admin": AdminPage,
  "/admin/pipeline": AdminPipelinePage,
  "/admin/jobs/overview": AdminJobsOverviewPage,
  "/admin/analytics": AdminAnalyticsPage,
  "/admin/new-registrations": AdminNewRegistrationsPage,
  "/admin/review": AdminReviewQueuePage,
  "/admin/candidates": AdminCandidatesPage,
  "/admin/scheduling": AdminSchedulingPage,
  "/admin/candidates/:recordId": AdminCandidateRecordPage,
  "/admin/candidates/:recordId/file": AdminCandidateFilePage,
  "/admin/candidates/:recordId/threads/:threadId": AdminCandidateThreadPage,
  "/admin/referrers": AdminReferrerQueuePage,
  "/admin/referrers/:accountId": AdminReferrerAccountPage,
  "/admin/referrer-threads/:threadId": AdminReferrerThreadPage,
  "/admin/deletion-requests": AdminDeletionRequestsPage,
  "/admin/search": AdminSearchPage,
  "/admin/skills": AdminSkillInsightsPage,
  "/admin/jobs": AdminJobsPage,
  "/admin/jobs/new": AdminJobFormPage,
  "/admin/jobs/:jobId": AdminJobDetailPage,
  "/admin/jobs/:jobId/edit": AdminJobFormPage,
  "/admin/jobs/:jobId/ranking": AdminJobRankingPage,
  "/admin/external-jobs": AdminExternalCompaniesPage,
  "/admin/external-jobs/companies/new": AdminExternalSourceFormPage,
  "/admin/external-jobs/companies/:companyId": AdminExternalSourceFormPage,
  "/admin/external-jobs/runs": AdminExternalIngestionRunsPage,
  "/admin/external-jobs/review": AdminExternalReviewQueuePage,
  "/admin/external-jobs/review/:reviewItemId": AdminExternalReviewDetailPage,
  "/admin/applications": AdminApplicationsPage,
  "/admin/applications/:applicationId": AdminApplicationDetailPage,
  "/admin/referral-requests": AdminReferralRequestsPage,
  "/admin/referral-requests/:requestId": AdminReferralRequestDetailPage,
};

function accessKey(access: AccessRule): string {
  return typeof access === "string" ? access : access.join(",");
}

function renderRoute(path: string) {
  const Element = ELEMENTS[path];
  if (!Element) throw new Error(`No page registered for route ${path}`);
  return <Route key={path} path={path} element={<Element />} />;
}

/** Signed-in route groups in table order, one `RouteGuard` per access rule. */
function guardedGroups(): { access: AccessRule; paths: string[] }[] {
  const groups = new Map<string, { access: AccessRule; paths: string[] }>();
  for (const route of ROUTES) {
    if (route.access === "public") continue;
    const key = accessKey(route.access);
    const group = groups.get(key) ?? { access: route.access, paths: [] };
    group.paths.push(route.path);
    groups.set(key, group);
  }
  return [...groups.values()];
}

/**
 * Route tree (design "Architecture"): public screens in `PublicLayout`;
 * everything else behind `AuthGate` inside `AppShell`, where `RouteGuard`
 * shows the not-authorized page with the user's own navigation and never
 * mounts the forbidden page (requirements 5.14, 8.12).
 */
export default function App() {
  return (
    <>
      <AuthNavigationBridge />
      <Routes>
        <Route element={<PublicLayout />}>
          {ROUTES.filter((route) => route.access === "public").map((route) =>
            renderRoute(route.path),
          )}
        </Route>
        <Route element={<AuthGate />}>
          <Route element={<AppShell />}>
            {guardedGroups().map(({ access, paths }) => (
              <Route
                key={accessKey(access)}
                element={
                  <RouteGuard
                    roles={typeof access === "string" ? undefined : access}
                  />
                }
              >
                {paths.map(renderRoute)}
              </Route>
            ))}
          </Route>
        </Route>
        <Route path="*" element={<NotFoundRoute />} />
      </Routes>
    </>
  );
}
