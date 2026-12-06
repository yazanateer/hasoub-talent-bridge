import { act, screen } from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import type { Account } from "@/lib/auth/authApi";
import type { GoogleOutcome } from "@/lib/auth/googleApi";
import { rememberGoogleStart } from "@/lib/auth/googleFlow";
import { peekIntent, rememberReturnTarget } from "@/lib/auth/returnIntent";
import { peekReturnLocation } from "@/lib/auth/returnLocation";
import { clearSession, getTokens } from "@/lib/auth/sessionStore";
import { GoogleCallbackPage } from "@/pages/GoogleCallbackPage";
import { WithLandings } from "@/test/googleTestUtils";
import { renderWithProviders } from "@/test/renderWithProviders";

const api = vi.hoisted(() => ({
  complete: vi.fn<(input: unknown) => Promise<GoogleOutcome>>(),
  me: vi.fn<() => Promise<Account>>(),
}));

vi.mock("@/lib/auth/googleApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/googleApi")>()),
  completeGoogle: (input: unknown) => api.complete(input),
}));

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => api.me(),
}));

const TOKEN = {
  access_token: "access",
  token_type: "bearer" as const,
  expires_in: 900,
  refresh_token: "refresh",
};

function account(role: Account["role"]): Account {
  return {
    id: "acc-1",
    email: "lina@example.org",
    role,
    account_state: "Active",
    created_at: "2026-11-27T00:00:00Z",
  };
}

function outcome(overrides: Partial<GoogleOutcome>): GoogleOutcome {
  return {
    outcome: "session",
    token: TOKEN,
    new_account: false,
    return_to: null,
    ticket: null,
    name: null,
    ...overrides,
  };
}

function refused(code: string, status = 400): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError("failed", String(status), config, null, {
    status,
    statusText: "",
    headers: {},
    config,
    data: { error: { code, message: "technical" } },
  });
}

function visit(query: string, strict = false) {
  const page = (
    <WithLandings path="/auth/google/callback" page={<GoogleCallbackPage />} />
  );
  return renderWithProviders(
    strict ? <StrictMode>{page}</StrictMode> : page,
    `/auth/google/callback${query}`,
  );
}

async function landed(): Promise<string> {
  return (await screen.findByTestId("landed")).textContent ?? "";
}

beforeEach(() => {
  api.me.mockResolvedValue(account("Candidate"));
  vi.spyOn(window.history, "replaceState");
});

afterEach(async () => {
  vi.restoreAllMocks();
  api.complete.mockReset();
  api.me.mockReset();
  clearSession();
  window.sessionStorage.clear();
  await act(() => i18n.changeLanguage("en"));
});

describe("GoogleCallbackPage (google-sign-in 5.3)", () => {
  it("removes the code from the address before anything else", async () => {
    api.complete.mockResolvedValue(outcome({}));
    visit("?code=secret-code&state=s");

    await landed();
    expect(window.history.replaceState).toHaveBeenCalledWith(
      null,
      "",
      "/auth/google/callback",
    );
    expect(api.complete).toHaveBeenCalledWith({
      code: "secret-code",
      state: "s",
    });
  });

  // The page also guards against React re-running its effect; in this test
  // environment React runs it once even under StrictMode, so this checks the
  // outcome, not the guard itself.
  it("exchanges the code once under StrictMode", async () => {
    api.complete.mockResolvedValue(outcome({}));
    visit("?code=c&state=s", true);

    await landed();
    expect(api.complete).toHaveBeenCalledTimes(1);
  });

  it("opens the session and lands like a password sign-in", async () => {
    api.me.mockResolvedValue(account("Referrer"));
    api.complete.mockResolvedValue(outcome({}));
    visit("?code=c&state=s");

    expect(await landed()).toBe("/home");
    expect(getTokens()).toEqual({
      accessToken: "access",
      refreshToken: "refresh",
    });
  });

  it("keeps an allowed return location", async () => {
    api.complete.mockResolvedValue(outcome({ return_to: "/candidate/jobs" }));
    visit("?code=c&state=s");

    expect(await landed()).toBe("/candidate/jobs");
  });

  it("takes a new Candidate to the registration form with the Google name", async () => {
    api.complete.mockResolvedValue(
      outcome({ new_account: true, name: "Lina" }),
    );
    visit("?code=c&state=s");

    expect(await landed()).toBe('/candidate/register {"prefillName":"Lina"}');
  });

  it("asks a new person for the Role with the ticket", async () => {
    api.complete.mockResolvedValue(
      outcome({
        outcome: "choose_role",
        token: null,
        ticket: "t-1",
        name: "Lina",
      }),
    );
    visit("?code=c&state=s");

    expect(await landed()).toBe(
      '/auth/google/role {"ticket":"t-1","name":"Lina"}',
    );
    expect(getTokens()).toBeNull();
  });

  it("returns a link to the account page with a confirmation", async () => {
    api.complete.mockResolvedValue(outcome({ outcome: "linked", token: null }));
    visit("?code=c&state=s");

    expect(await landed()).toBe(
      '/account {"googleNotice":"auth.google.methods.linkedDone"}',
    );
  });

  it.each([
    ["?error=access_denied&state=s", "auth.google.cancelled"],
    ["?state=s", "auth.google.failed"],
    ["", "auth.google.failed"],
  ])("goes back to the starting page after %s", async (query, message) => {
    rememberGoogleStart("/register");
    visit(query);

    expect(await landed()).toBe(`/register {"googleMessage":"${message}"}`);
    expect(api.complete).not.toHaveBeenCalled();
  });

  it.each([
    [refused("google_sign_in_failed"), "auth.google.failed"],
    [refused("google_unavailable", 503), "auth.google.unavailable"],
    [refused("link_required", 409), "auth.google.linkRequired"],
  ])("explains a refusal in plain words", async (error, message) => {
    api.complete.mockRejectedValue(error);
    visit("?code=c&state=s");

    expect(await landed()).toBe(`/sign-in {"googleMessage":"${message}"}`);
    expect(getTokens()).toBeNull();
  });

  it("tells the person what is happening meanwhile", () => {
    api.complete.mockReturnValue(new Promise(() => undefined));
    visit("?code=c&state=s");

    expect(screen.getByRole("status")).toHaveTextContent(
      "Signing you in with Google…",
    );
  });

  describe("stored Return_Target (public-job-board-cv-match 3.5, 3.6, 4.2)", () => {
    it("lands an existing Candidate where a password sign-in would", async () => {
      rememberReturnTarget("/candidate/cv", "match_my_cv");
      api.complete.mockResolvedValue(outcome({}));
      visit("?code=c&state=s");

      expect(await landed()).toBe("/candidate/cv");
      expect(peekReturnLocation()).toBeNull();
    });

    it("keeps the target for a new Candidate going to registration", async () => {
      rememberReturnTarget("/candidate/cv", "match_my_cv");
      api.complete.mockResolvedValue(outcome({ new_account: true }));
      visit("?code=c&state=s");

      expect(await landed()).toBe("/candidate/register");
      expect(peekReturnLocation()).toBe("/candidate/cv");
      expect(peekIntent("/candidate/cv")).toBe("match_my_cv");
    });

    it.each(["Referrer", "HL_Admin"] as const)(
      "discards the pair for %s",
      async (role) => {
        api.me.mockResolvedValue(account(role));
        rememberReturnTarget("/candidate/cv", "match_my_cv");
        api.complete.mockResolvedValue(outcome({}));
        visit("?code=c&state=s");

        expect(await landed()).toBe(role === "Referrer" ? "/home" : "/admin");
        expect(peekReturnLocation()).toBeNull();
        expect(peekIntent("/candidate/cv")).toBeNull();
      },
    );

    it.each([
      ["?error=access_denied&state=s", "auth.google.cancelled"],
      ["?code=c&state=s", "auth.google.failed"],
    ])(
      "returns to the start page with the pair unchanged: %s",
      async (query) => {
        rememberReturnTarget("/candidate/cv", "match_my_cv");
        rememberGoogleStart("/sign-in");
        if (query.includes("code"))
          api.complete.mockRejectedValue(refused("google_sign_in_failed"));
        const started = Date.now();
        visit(query);

        expect(await landed()).toContain("/sign-in");
        expect(Date.now() - started).toBeLessThan(2000);
        expect(peekReturnLocation()).toBe("/candidate/cv");
        expect(peekIntent("/candidate/cv")).toBe("match_my_cv");
      },
    );
  });
});
