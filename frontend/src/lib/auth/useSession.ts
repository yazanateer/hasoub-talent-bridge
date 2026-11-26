import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useSyncExternalStore } from "react";

import {
  type Account,
  type Credentials,
  type TokenResponse,
  fetchMe,
  login,
  logout,
} from "@/lib/auth/authApi";
import {
  clearSession,
  getTokens,
  setTokens,
  subscribe,
} from "@/lib/auth/sessionStore";
import { suppressReturnLocation } from "@/lib/auth/returnLocation";

export const SESSION_QUERY_KEY = ["session", "me"] as const;

export interface UseSession {
  session: Account | undefined;
  isLoading: boolean;
  signIn: (credentials: Credentials) => Promise<Account>;
  /** Opens the Session for tokens another sign-in method issued (google-sign-in 2.2). */
  signInWithTokens: (issued: TokenResponse) => Promise<Account>;
  signOut: () => Promise<void>;
  signInError: unknown;
  isSigningIn: boolean;
}

export function useSession(): UseSession {
  const queryClient = useQueryClient();
  const tokens = useSyncExternalStore(subscribe, getTokens, getTokens);
  const hasToken = tokens !== null;

  const me = useQuery({
    queryKey: SESSION_QUERY_KEY,
    queryFn: fetchMe,
    enabled: hasToken,
    retry: false,
    staleTime: 60_000,
  });

  const signInWithTokens = useCallback(
    async (issued: TokenResponse): Promise<Account> => {
      setTokens({
        accessToken: issued.access_token,
        refreshToken: issued.refresh_token,
      });
      suppressReturnLocation(false);
      return queryClient.fetchQuery({
        queryKey: SESSION_QUERY_KEY,
        queryFn: fetchMe,
      });
    },
    [queryClient],
  );

  const signInMutation = useMutation({
    mutationFn: async (credentials: Credentials) =>
      signInWithTokens(await login(credentials)),
  });

  const signOut = useCallback(async () => {
    const refreshToken = getTokens()?.refreshToken;
    suppressReturnLocation(true);
    clearSession();
    queryClient.removeQueries({ queryKey: SESSION_QUERY_KEY });
    if (refreshToken) {
      // Best effort: the local session is already gone either way.
      await logout(refreshToken).catch(() => undefined);
    }
  }, [queryClient]);

  return {
    session: hasToken ? me.data : undefined,
    isLoading: hasToken && me.isPending,
    signIn: signInMutation.mutateAsync,
    signInWithTokens,
    signOut,
    signInError: signInMutation.error,
    isSigningIn: signInMutation.isPending,
  };
}
