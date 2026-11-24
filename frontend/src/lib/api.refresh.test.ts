import { act, renderHook } from "@testing-library/react";
import {
  AxiosError,
  AxiosHeaders,
  type AxiosAdapter,
  type InternalAxiosRequestConfig,
} from "axios";
import { createElement, type ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";
import * as authApi from "@/lib/auth/authApi";
import { setNavigator } from "@/lib/auth/navigation";
import { SESSION_EXPIRED_KEY } from "@/lib/auth/refresh";
import { RETURN_STORAGE_KEY } from "@/lib/auth/returnLocation";
import { clearSession, getTokens, setTokens } from "@/lib/auth/sessionStore";
import { useSession } from "@/lib/auth/useSession";

type Reply = { status: number; data?: unknown } | "network";

function stack(replies: {
  refresh: () => Reply;
  call: (token: string | undefined) => Reply;
}) {
  const seen: { url: string; token?: string }[] = [];
  const adapter: AxiosAdapter = async (config: InternalAxiosRequestConfig) => {
    const token = AxiosHeaders.from(config.headers)
      .get("Authorization")
      ?.toString()
      .replace("Bearer ", "");
    seen.push({ url: config.url ?? "", token });
    const reply = config.url?.endsWith("/identity/auth/refresh")
      ? replies.refresh()
      : replies.call(token);
    await new Promise((resolve) => setTimeout(resolve, 1));
    if (reply === "network")
      throw new AxiosError("Network Error", "ERR_NETWORK", config);
    const response = {
      data: reply.data ?? {},
      status: reply.status,
      statusText: "",
      headers: {},
      config,
    };
    if (reply.status >= 400) {
      throw new AxiosError(
        "failed",
        String(reply.status),
        config,
        null,
        response,
      );
    }
    return response;
  };
  return { adapter, seen };
}

const RENEWED = {
  status: 200,
  data: {
    access_token: "T2",
    refresh_token: "R2",
    token_type: "bearer",
    expires_in: 900,
  },
};

describe("session renewal (requirements 4.1-4.6, 13.3, 13.4)", () => {
  const navigate = vi.fn();
  let restore: () => void;
  beforeEach(() => {
    navigate.mockReset();
    restore = setNavigator(navigate);
    setTokens({ accessToken: "T1", refreshToken: "R1" });
    window.sessionStorage.clear();
  });
  afterEach(() => {
    restore();
    clearSession();
    vi.restoreAllMocks();
  });

  it("sends one renewal for concurrent 401s and retries each request once", async () => {
    const { adapter, seen } = stack({
      refresh: () => RENEWED,
      call: (token) =>
        token === "T2" ? { status: 200, data: { ok: token } } : { status: 401 },
    });
    const results = await Promise.all(
      [1, 2, 3].map((n) => api.get(`/candidates/x${n}`, { adapter })),
    );
    expect(results.map((r) => r.data)).toEqual([
      { ok: "T2" },
      { ok: "T2" },
      { ok: "T2" },
    ]);
    expect(seen.filter((s) => s.url.endsWith("/refresh"))).toHaveLength(1);
    for (const n of [1, 2, 3]) {
      expect(seen.filter((s) => s.url === `/candidates/x${n}`)).toHaveLength(2);
    }
    expect(getTokens()).toEqual({ accessToken: "T2", refreshToken: "R2" });
  });

  it("ends the session on a rejected renewal: tokens cleared, sign-in with notice", async () => {
    window.history.replaceState(null, "", "/candidate/applications?x=1");
    const { adapter } = stack({
      refresh: () => ({ status: 401 }),
      call: () => ({ status: 401 }),
    });
    await expect(api.get("/candidates/me", { adapter })).rejects.toBeInstanceOf(
      AxiosError,
    );
    expect(getTokens()).toBeNull();
    expect(navigate).toHaveBeenCalledWith("/sign-in");
    expect(window.sessionStorage.getItem(SESSION_EXPIRED_KEY)).toBe("1");
    expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBe(
      "/candidate/applications?x=1",
    );
    window.history.replaceState(null, "", "/");
  });

  it("keeps the session when the renewal is unreachable", async () => {
    const { adapter } = stack({
      refresh: () => "network",
      call: () => ({ status: 401 }),
    });
    await expect(api.get("/candidates/me", { adapter })).rejects.toBeInstanceOf(
      AxiosError,
    );
    expect(getTokens()).toEqual({ accessToken: "T1", refreshToken: "R1" });
    expect(navigate).not.toHaveBeenCalled();
  });

  it("does not renew twice when the repeated request is refused again", async () => {
    const { adapter, seen } = stack({
      refresh: () => RENEWED,
      call: () => ({ status: 401 }),
    });
    await expect(api.get("/candidates/me", { adapter })).rejects.toBeInstanceOf(
      AxiosError,
    );
    expect(seen.filter((s) => s.url.endsWith("/refresh"))).toHaveLength(1);
    expect(seen.filter((s) => s.url === "/candidates/me")).toHaveLength(2);
    expect(getTokens()).toBeNull();
    expect(navigate).toHaveBeenCalledWith("/sign-in");
  });

  it("clears both tokens on sign-out even when revocation fails", async () => {
    vi.spyOn(authApi, "logout").mockRejectedValue(new Error("offline"));
    const client = new QueryClient();
    const wrapper = ({ children }: { children: ReactNode }) =>
      createElement(QueryClientProvider, { client }, children);
    const { result } = renderHook(() => useSession(), { wrapper });
    await act(() => result.current.signOut());
    expect(getTokens()).toBeNull();
    expect(window.localStorage.getItem("htb.refreshToken")).toBeNull();
  });
});
