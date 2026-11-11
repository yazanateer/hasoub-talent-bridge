import { Route, Routes } from "react-router";

import { AuthNavigationBridge } from "@/components/AuthNavigationBridge";
import { RouteGuard } from "@/components/RouteGuard";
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
import { CANDIDATE_SCHEDULING_PATH } from "@/lib/scheduling/paths";
import AccountPage from "@/pages/AccountPage";
import AdminCandidateFilePage from "@/pages/AdminCandidateFilePage";
import AdminCandidateRecordPage from "@/pages/AdminCandidateRecordPage";
import AdminDeletionRequestsPage from "@/pages/AdminDeletionRequestsPage";
import AdminJobRankingPage from "@/pages/AdminJobRankingPage";
import AdminPage from "@/pages/AdminPage";
import AdminReviewQueuePage from "@/pages/AdminReviewQueuePage";
import AdminSearchPage from "@/pages/AdminSearchPage";
import CandidateCvPage from "@/pages/CandidateCvPage";
import CandidateFilePage from "@/pages/CandidateFilePage";
import CandidateMatchesPage from "@/pages/CandidateMatchesPage";
import CandidateProfilePage from "@/pages/CandidateProfilePage";
import CandidateRegistrationPage from "@/pages/CandidateRegistrationPage";
import CandidateSchedulingPage from "@/pages/CandidateSchedulingPage";
import HomePage from "@/pages/HomePage";
import NotAuthorizedPage from "@/pages/NotAuthorizedPage";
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
            path={CANDIDATE_MATCHES_PATH}
            element={<CandidateMatchesPage />}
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
            path={ADMIN_DELETION_REQUESTS_PATH}
            element={<AdminDeletionRequestsPage />}
          />
          <Route
            path={ADMIN_JOB_RANKING_ROUTE}
            element={<AdminJobRankingPage />}
          />
          <Route path={ADMIN_SEARCH_PATH} element={<AdminSearchPage />} />
        </Route>
      </Routes>
    </>
  );
}
