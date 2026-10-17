import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Account, TokenResponse } from "@/lib/auth/authApi";
import { clearSession, getTokens } from "@/lib/auth/sessionStore";
import { useSession } from "@/lib/auth/useSession";

const api = vi.hoisted(() => ({
  login: vi.fn<() => Promise<TokenResponse>>(),
  logout: vi.fn<(refreshToken: string) => Promise<void>>(),
  fetchMe: vi.fn<() => Promise<Account>>(),
}));

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  login: () => api.login(),
  logout: (token: string) => api.logout(token),
  fetchMe: () => api.fetchMe(),
}));

const me: Account = {
  id: "acc-1",
  email: "user@hasoub.org",
  role: "Candidate",
  account_state: "Active",
  created_at: "2026-10-17T00:00:00Z",
};

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("useSession", () => {
  afterEach(() => {
    clearSession();
    vi.clearAllMocks();
  });

  it("signs in, then signs out to an unauthenticated state", async () => {
    api.login.mockResolvedValue({
      access_token: "access",
      refresh_token: "refresh",
      token_type: "bearer",
      expires_in: 900,
    });
    api.fetchMe.mockResolvedValue(me);
    api.logout.mockResolvedValue();
    const { result } = renderHook(() => useSession(), { wrapper });
    expect(result.current.session).toBeUndefined();

    await act(() =>
      result.current.signIn({ email: me.email, password: "secret" }),
    );
    await waitFor(() => expect(result.current.session).toEqual(me));
    expect(getTokens()).toEqual({
      accessToken: "access",
      refreshToken: "refresh",
    });

    await act(() => result.current.signOut());
    expect(getTokens()).toBeNull();
    expect(result.current.session).toBeUndefined();
    expect(result.current.isLoading).toBe(false);
    expect(api.logout).toHaveBeenCalledWith("refresh");
  });

  it("clears local credentials even when the logout call fails", async () => {
    api.login.mockResolvedValue({
      access_token: "a",
      refresh_token: "r",
      token_type: "bearer",
      expires_in: 900,
    });
    api.fetchMe.mockResolvedValue(me);
    api.logout.mockRejectedValue(new Error("offline"));
    const { result } = renderHook(() => useSession(), { wrapper });
    await act(() => result.current.signIn({ email: me.email, password: "x" }));
    await act(() => result.current.signOut());
    expect(getTokens()).toBeNull();
  });
});
