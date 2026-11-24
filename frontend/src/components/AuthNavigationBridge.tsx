import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { useNavigate } from "react-router";

import { setNavigator } from "@/lib/auth/navigation";
import { getTokens, subscribe } from "@/lib/auth/sessionStore";

/**
 * Routes interceptor-driven redirects (401/403) through the app's router, and
 * clears every cached query when the session ends, so one user's records are
 * never shown to the next user in the same tab (design 3.2).
 */
export function AuthNavigationBridge() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  useEffect(
    () => setNavigator((path) => void navigate(path, { replace: true })),
    [navigate],
  );
  useEffect(() => {
    let signedIn = getTokens() !== null;
    return subscribe(() => {
      const now = getTokens() !== null;
      if (signedIn && !now) queryClient.clear();
      signedIn = now;
    });
  }, [queryClient]);
  return null;
}
