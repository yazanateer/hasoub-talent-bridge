import { Navigate, Outlet, useLocation } from "react-router";

import { LoadingState } from "@/components/patterns/PageStates";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { rememberReturnLocation } from "@/lib/auth/returnLocation";
import { useSession } from "@/lib/auth/useSession";

/**
 * Requires a Session for everything inside the shell. A Visitor goes to
 * sign-in; the location they asked for is kept for after sign-in.
 */
export function AuthGate() {
  const { session, isLoading } = useSession();
  const location = useLocation();
  if (isLoading) return <LoadingState />;
  if (!session) {
    rememberReturnLocation(location.pathname + location.search + location.hash);
    return (
      <Navigate to={SIGN_IN_PATH} replace state={{ from: location.pathname }} />
    );
  }
  return <Outlet />;
}
