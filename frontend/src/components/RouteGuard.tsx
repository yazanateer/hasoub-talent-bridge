import { useTranslation } from "react-i18next";
import { Navigate, Outlet, useLocation } from "react-router";

import type { Role } from "@/lib/auth/authApi";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { useSession } from "@/lib/auth/useSession";
import { NotAuthorizedPage } from "@/pages/NotAuthorizedPage";

interface RouteGuardProps {
  /** Roles allowed to see the nested routes; omit to allow any signed-in role. */
  roles?: readonly Role[];
}

/**
 * Usability aid only: the backend enforces every rule. Unauthenticated users go
 * to sign-in; signed-in users without a permitted role see the not-authorized view.
 */
export function RouteGuard({ roles }: RouteGuardProps) {
  const { t } = useTranslation();
  const { session, isLoading } = useSession();
  const location = useLocation();

  if (isLoading) {
    return (
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  if (!session) {
    return (
      <Navigate to={SIGN_IN_PATH} replace state={{ from: location.pathname }} />
    );
  }
  if (roles && !roles.includes(session.role)) {
    return <NotAuthorizedPage />;
  }
  return <Outlet />;
}
