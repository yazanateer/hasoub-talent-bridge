import { useQuery } from "@tanstack/react-query";

import { fetchAuthOptions } from "@/lib/auth/googleApi";

export const AUTH_OPTIONS_QUERY_KEY = ["auth", "options"] as const;

/**
 * Which sign-in methods to offer, read once per session (google-sign-in 1.1 to
 * 1.3). While loading, or if the request fails, Google is not offered: the
 * email-and-password form always works on its own (1.4).
 */
export function useAuthOptions(): { google: boolean } {
  const query = useQuery({
    queryKey: AUTH_OPTIONS_QUERY_KEY,
    queryFn: fetchAuthOptions,
    staleTime: Infinity,
    retry: false,
  });
  return { google: query.data?.google === true };
}
