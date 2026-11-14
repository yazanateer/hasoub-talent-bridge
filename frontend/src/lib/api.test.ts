import {
  AxiosError,
  AxiosHeaders,
  type AxiosAdapter,
  type InternalAxiosRequestConfig,
} from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { API_ORIGIN, api } from "@/lib/api";
import { setNavigator } from "@/lib/auth/navigation";
import { clearSession, getTokens, setTokens } from "@/lib/auth/sessionStore";

let seen: InternalAxiosRequestConfig[] = [];

function respondWith(status: number, data: unknown = {}): AxiosAdapter {
  return async (config) => {
    seen.push(config);
    const response = {
      data,
      status,
      statusText: String(status),
      headers: {},
      config,
    };
    if (status >= 400) {
      throw new AxiosError("failed", String(status), config, null, response);
    }
    return response;
  };
}

describe("api client", () => {
  const navigate = vi.fn();
  let restoreNavigator: () => void;

  beforeEach(() => {
    seen = [];
    navigate.mockReset();
    restoreNavigator = setNavigator(navigate);
    setTokens({ accessToken: "access-123", refreshToken: "refresh-456" });
  });

  afterEach(() => {
    restoreNavigator();
    clearSession();
  });

  it("uses one public API origin and no internal service address", () => {
    expect(API_ORIGIN).toBe(import.meta.env.VITE_API_ORIGIN || "/api");
    expect(api.defaults.baseURL).toBe(API_ORIGIN);
    expect(API_ORIGIN).not.toMatch(/localhost:80\d\d|:800[1-5]/);
  });

  it("attaches the access token as a bearer credential", async () => {
    await api.get("/identity/accounts", { adapter: respondWith(200) });
    const headers = AxiosHeaders.from(seen[0]!.headers);
    expect(headers.get("Authorization")).toBe("Bearer access-123");
  });

  it("sends no Authorization header without a session", async () => {
    clearSession();
    await api.get("/identity/accounts", { adapter: respondWith(200) });
    expect(AxiosHeaders.from(seen[0]!.headers).has("Authorization")).toBe(
      false,
    );
  });

  it("clears the session and redirects to sign-in on 401", async () => {
    await expect(
      api.get("/identity/accounts", { adapter: respondWith(401) }),
    ).rejects.toBeInstanceOf(AxiosError);
    expect(getTokens()).toBeNull();
    expect(navigate).toHaveBeenCalledWith("/sign-in");
  });

  it("shows not-authorized on 403 without clearing the session", async () => {
    await expect(
      api.get("/identity/accounts", { adapter: respondWith(403) }),
    ).rejects.toBeInstanceOf(AxiosError);
    expect(getTokens()?.accessToken).toBe("access-123");
    expect(navigate).toHaveBeenCalledWith("/not-authorized");
  });

  it.each(["browsing_not_available", "referrer_not_approved"])(
    "leaves a 403 %s to the calling page without navigating",
    async (code) => {
      await expect(
        api.get("/jobs/candidate/jobs", {
          adapter: respondWith(403, { error: { code } }),
        }),
      ).rejects.toBeInstanceOf(AxiosError);
      expect(navigate).not.toHaveBeenCalled();
      expect(getTokens()?.accessToken).toBe("access-123");
    },
  );

  it("still sends any other 403 to not-authorized", async () => {
    await expect(
      api.get("/jobs/admin/jobs", {
        adapter: respondWith(403, { error: { code: "forbidden" } }),
      }),
    ).rejects.toBeInstanceOf(AxiosError);
    expect(navigate).toHaveBeenCalledWith("/not-authorized");
    expect(getTokens()?.accessToken).toBe("access-123");
  });

  it("still clears the session on 401 even with an error code", async () => {
    await expect(
      api.get("/jobs/referrer/jobs", {
        adapter: respondWith(401, { error: { code: "referrer_not_approved" } }),
      }),
    ).rejects.toBeInstanceOf(AxiosError);
    expect(getTokens()).toBeNull();
    expect(navigate).toHaveBeenCalledWith("/sign-in");
  });

  it("leaves failed sign-in attempts to the form", async () => {
    await expect(
      api.post("/identity/auth/login", {}, { adapter: respondWith(401) }),
    ).rejects.toBeInstanceOf(AxiosError);
    expect(navigate).not.toHaveBeenCalled();
  });
});
