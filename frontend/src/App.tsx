import { Route, Routes } from "react-router";

import { AuthNavigationBridge } from "@/components/AuthNavigationBridge";
import { RouteGuard } from "@/components/RouteGuard";
import { NOT_AUTHORIZED_PATH, SIGN_IN_PATH } from "@/lib/auth/navigation";
import AccountPage from "@/pages/AccountPage";
import AdminPage from "@/pages/AdminPage";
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
        <Route element={<RouteGuard roles={["HL_Admin"]} />}>
          <Route path="/admin" element={<AdminPage />} />
        </Route>
      </Routes>
    </>
  );
}
