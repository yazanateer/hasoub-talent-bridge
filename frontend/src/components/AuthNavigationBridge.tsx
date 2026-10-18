import { useEffect } from "react";
import { useNavigate } from "react-router";

import { setNavigator } from "@/lib/auth/navigation";

/** Routes interceptor-driven redirects (401/403) through the app's router. */
export function AuthNavigationBridge() {
  const navigate = useNavigate();
  useEffect(
    () => setNavigator((path) => void navigate(path, { replace: true })),
    [navigate],
  );
  return null;
}
