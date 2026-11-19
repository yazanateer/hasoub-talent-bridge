import { Route, Routes } from "react-router";

import { AuthNavigationBridge } from "@/components/AuthNavigationBridge";
import { RouteGuard } from "@/components/RouteGuard";
import {
  ADMIN_APPLICATION_ROUTE,
  ADMIN_APPLICATIONS_PATH,
  CANDIDATE_APPLICATIONS_PATH,
} from "@/lib/applications/paths";
import { NOT_AUTHORIZED_PATH, SIGN_IN_PATH } from "@/lib/auth/navigation";
import {
  ADMIN_DELETION_REQUESTS_PATH,
  ADMIN_REVIEW_QUEUE_PATH,
  CANDIDATE_CV_PATH,
  CANDIDATE_FILE_PATH,
  CANDIDATE_PROFILE_PATH,
  CANDIDATE_REGISTER_PATH,
} from "@/lib/candidates/paths";
import {
  ADMIN_JOB_RANKING_ROUTE,
  ADMIN_SEARCH_PATH,
  CANDIDATE_MATCHES_PATH,
} from "@/lib/matching/paths";
import {
  ADMIN_JOB_EDIT_ROUTE,
  ADMIN_JOB_NEW_PATH,
  ADMIN_JOB_ROUTE,
  ADMIN_JOBS_PATH,
  CANDIDATE_JOB_ROUTE,
  CANDIDATE_JOBS_PATH,
  REFERRER_JOB_EDIT_ROUTE,
  REFERRER_JOB_NEW_PATH,
  REFERRER_JOBS_PATH,
} from "@/lib/jobs/paths";
import {
  ADMIN_REFERRERS_PATH,
  REFERRER_PROFILE_PATH,
} from "@/lib/referrers/paths";
import { CANDIDATE_SCHEDULING_PATH } from "@/lib/scheduling/paths";
import {
  ADMIN_CANDIDATE_THREAD_ROUTE,
  ADMIN_REFERRER_ACCOUNT_ROUTE,
  ADMIN_REFERRER_THREAD_ROUTE,
  CANDIDATE_THREAD_ROUTE,
  REFERRER_THREAD_ROUTE,
  REFERRER_THREADS_PATH,
} from "@/lib/threads/paths";
import AccountPage from "@/pages/AccountPage";
import AdminApplicationDetailPage from "@/pages/AdminApplicationDetailPage";
import AdminApplicationsPage from "@/pages/AdminApplicationsPage";
import AdminCandidateFilePage from "@/pages/AdminCandidateFilePage";
import AdminCandidateRecordPage from "@/pages/AdminCandidateRecordPage";
import AdminCandidateThreadPage from "@/pages/AdminCandidateThreadPage";
import AdminDeletionRequestsPage from "@/pages/AdminDeletionRequestsPage";
import AdminJobDetailPage from "@/pages/AdminJobDetailPage";
import AdminJobFormPage from "@/pages/AdminJobFormPage";
import AdminJobRankingPage from "@/pages/AdminJobRankingPage";
import AdminJobsPage from "@/pages/AdminJobsPage";
import AdminPage from "@/pages/AdminPage";
import AdminReferrerAccountPage from "@/pages/AdminReferrerAccountPage";
import AdminReferrerQueuePage from "@/pages/AdminReferrerQueuePage";
import AdminReferrerThreadPage from "@/pages/AdminReferrerThreadPage";
import AdminReviewQueuePage from "@/pages/AdminReviewQueuePage";
import AdminSearchPage from "@/pages/AdminSearchPage";
import CandidateApplicationsPage from "@/pages/CandidateApplicationsPage";
import CandidateCvPage from "@/pages/CandidateCvPage";
import CandidateFilePage from "@/pages/CandidateFilePage";
import CandidateJobDetailPage from "@/pages/CandidateJobDetailPage";
import CandidateJobsPage from "@/pages/CandidateJobsPage";
import CandidateMatchesPage from "@/pages/CandidateMatchesPage";
import CandidateProfilePage from "@/pages/CandidateProfilePage";
import CandidateRegistrationPage from "@/pages/CandidateRegistrationPage";
import CandidateSchedulingPage from "@/pages/CandidateSchedulingPage";
import CandidateThreadPage from "@/pages/CandidateThreadPage";
import HomePage from "@/pages/HomePage";
import NotAuthorizedPage from "@/pages/NotAuthorizedPage";
import ReferrerJobFormPage from "@/pages/ReferrerJobFormPage";
import ReferrerJobsPage from "@/pages/ReferrerJobsPage";
import ReferrerProfilePage from "@/pages/ReferrerProfilePage";
import ReferrerThreadPage from "@/pages/ReferrerThreadPage";
import ReferrerThreadsPage from "@/pages/ReferrerThreadsPage";
import SignInPage from "@/pages/SignInPage";

export default function App() {
  return (
    <>
      <AuthNavigationBridge />
      <Routes>
        <Route path="/" element={<HomePage />} />
        <Route path={SIGN_IN_PATH} element={<SignInPage />} />
        <Route path={NOT_AUTHORIZED_PATH} element={<NotAuthorizedPage />} />
        <Route element={<RouteGuard />}>
          <Route path="/account" element={<AccountPage />} />
        </Route>
        <Route element={<RouteGuard roles={["Candidate"]} />}>
          <Route
            path={CANDIDATE_REGISTER_PATH}
            element={<CandidateRegistrationPage />}
          />
          <Route
            path={CANDIDATE_PROFILE_PATH}
            element={<CandidateProfilePage />}
          />
          <Route path={CANDIDATE_CV_PATH} element={<CandidateCvPage />} />
          <Route
            path={CANDIDATE_SCHEDULING_PATH}
            element={<CandidateSchedulingPage />}
          />
          <Route path={CANDIDATE_FILE_PATH} element={<CandidateFilePage />} />
          <Route
            path={CANDIDATE_THREAD_ROUTE}
            element={<CandidateThreadPage />}
          />
          <Route
            path={CANDIDATE_MATCHES_PATH}
            element={<CandidateMatchesPage />}
          />
          <Route path={CANDIDATE_JOBS_PATH} element={<CandidateJobsPage />} />
          <Route
            path={CANDIDATE_JOB_ROUTE}
            element={<CandidateJobDetailPage />}
          />
          <Route
            path={CANDIDATE_APPLICATIONS_PATH}
            element={<CandidateApplicationsPage />}
          />
        </Route>
        <Route element={<RouteGuard roles={["Referrer"]} />}>
          <Route
            path={REFERRER_PROFILE_PATH}
            element={<ReferrerProfilePage />}
          />
          <Route path={REFERRER_JOBS_PATH} element={<ReferrerJobsPage />} />
          <Route
            path={REFERRER_JOB_NEW_PATH}
            element={<ReferrerJobFormPage />}
          />
          <Route
            path={REFERRER_JOB_EDIT_ROUTE}
            element={<ReferrerJobFormPage />}
          />
          <Route
            path={REFERRER_THREADS_PATH}
            element={<ReferrerThreadsPage />}
          />
          <Route
            path={REFERRER_THREAD_ROUTE}
            element={<ReferrerThreadPage />}
          />
        </Route>
        <Route element={<RouteGuard roles={["HL_Admin"]} />}>
          <Route path="/admin" element={<AdminPage />} />
          <Route
            path={ADMIN_REVIEW_QUEUE_PATH}
            element={<AdminReviewQueuePage />}
          />
          <Route
            path="/admin/candidates/:recordId"
            element={<AdminCandidateRecordPage />}
          />
          <Route
            path="/admin/candidates/:recordId/file"
            element={<AdminCandidateFilePage />}
          />
          <Route
            path={ADMIN_CANDIDATE_THREAD_ROUTE}
            element={<AdminCandidateThreadPage />}
          />
          <Route
            path={ADMIN_REFERRER_ACCOUNT_ROUTE}
            element={<AdminReferrerAccountPage />}
          />
          <Route
            path={ADMIN_REFERRER_THREAD_ROUTE}
            element={<AdminReferrerThreadPage />}
          />
          <Route
            path={ADMIN_DELETION_REQUESTS_PATH}
            element={<AdminDeletionRequestsPage />}
          />
          <Route
            path={ADMIN_JOB_RANKING_ROUTE}
            element={<AdminJobRankingPage />}
          />
          <Route path={ADMIN_SEARCH_PATH} element={<AdminSearchPage />} />
          <Route
            path={ADMIN_REFERRERS_PATH}
            element={<AdminReferrerQueuePage />}
          />
          <Route path={ADMIN_JOBS_PATH} element={<AdminJobsPage />} />
          <Route path={ADMIN_JOB_NEW_PATH} element={<AdminJobFormPage />} />
          <Route path={ADMIN_JOB_ROUTE} element={<AdminJobDetailPage />} />
          <Route path={ADMIN_JOB_EDIT_ROUTE} element={<AdminJobFormPage />} />
          <Route
            path={ADMIN_APPLICATIONS_PATH}
            element={<AdminApplicationsPage />}
          />
          <Route
            path={ADMIN_APPLICATION_ROUTE}
            element={<AdminApplicationDetailPage />}
          />
        </Route>
      </Routes>
    </>
  );
}
