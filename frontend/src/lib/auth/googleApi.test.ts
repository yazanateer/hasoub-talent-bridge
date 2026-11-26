import { AxiosError, AxiosHeaders } from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import { api } from "@/lib/api";
import {
  chooseGoogleRole,
  completeGoogle,
  fetchAuthOptions,
  fetchSignInMethods,
  googleErrorKey,
  startGoogle,
  unlinkGoogle,
} from "@/lib/auth/googleApi";

function failure(status: number, code?: string): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError("failed", "ERR", { headers }, null, {
    status,
    statusText: "",
    headers: {},
    config: { headers },
    data: code ? { error: { code, message: "technical text" } } : {},
  });
}

afterEach(async () => {
  vi.restoreAllMocks();
  await i18n.changeLanguage("en");
});

describe("Google requests (google-sign-in 5.1)", () => {
  it("call the identity routes through the single API origin", async () => {
    const get = vi
      .spyOn(api, "get")
      .mockResolvedValue({ data: { google: true } });
    const post = vi.spyOn(api, "post").mockResolvedValue({ data: {} });
    const del = vi.spyOn(api, "delete").mockResolvedValue({ data: null });

    await fetchAuthOptions();
    await fetchSignInMethods();
    await startGoogle({
      intent: "sign_up",
      role: "Candidate",
      return_to: "/home",
    });
    await completeGoogle({ code: "c", state: "s" });
    await chooseGoogleRole({ ticket: "t", role: "Referrer" });
    await unlinkGoogle();

    expect(get.mock.calls.map(([url]) => url)).toEqual([
      "/identity/auth/options",
      "/identity/auth/sign-in-methods",
    ]);
    expect(post.mock.calls.map(([url, body]) => [url, body])).toEqual([
      [
        "/identity/auth/google/start",
        { intent: "sign_up", role: "Candidate", return_to: "/home" },
      ],
      ["/identity/auth/google/complete", { code: "c", state: "s" }],
      ["/identity/auth/google/role", { ticket: "t", role: "Referrer" }],
    ]);
    expect(del).toHaveBeenCalledWith("/identity/auth/google/link");
  });
});

describe("googleErrorKey (requirements 7.2 to 7.4)", () => {
  it.each([
    [failure(503, "google_unavailable"), "auth.google.unavailable"],
    [failure(409, "link_required"), "auth.google.linkRequired"],
    [failure(409, "password_required"), "auth.google.passwordRequired"],
    [failure(400, "google_sign_in_failed"), "auth.google.failed"],
    [failure(404, "google_disabled"), "auth.google.failed"],
    [failure(500), "auth.google.failed"],
    [new AxiosError("Network Error"), "auth.errors.generic"],
    [new Error("boom"), "auth.errors.generic"],
  ])("maps a failure to a plain message", (error, key) => {
    expect(googleErrorKey(error)).toBe(key);
  });

  it.each(["en", "ar", "he"])(
    "has every message in %s, without the server's text",
    async (language) => {
      await i18n.changeLanguage(language);
      for (const status of [503, 409, 400]) {
        const code = {
          503: "google_unavailable",
          409: "link_required",
          400: "x",
        }[status];
        const key = googleErrorKey(failure(status, code));
        const text = i18n.t(key);
        expect(text).not.toBe(key);
        expect(text).not.toContain("technical text");
      }
    },
  );
});
