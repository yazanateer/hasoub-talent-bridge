import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import type { Account, Role, TokenResponse } from "@/lib/auth/authApi";
import * as googleApi from "@/lib/auth/googleApi";
import {
  INTENT_STORAGE_KEY,
  rememberReturnTarget,
} from "@/lib/auth/returnIntent";
import { RETURN_STORAGE_KEY } from "@/lib/auth/returnLocation";
import { clearSession } from "@/lib/auth/sessionStore";
import { SignInPage } from "@/pages/SignInPage";
import { renderWithProviders } from "@/test/renderWithProviders";

const login = vi.fn<() => Promise<TokenResponse>>();
const fetchMe = vi.fn<() => Promise<Account>>();

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  login: () => login(),
  fetchMe: () => fetchMe(),
}));

function apiError(status: number, code: string): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError("failed", String(status), config, null, {
    status,
    statusText: "",
    headers: {},
    config,
    data: { error: { code, message: "", field: null } },
  });
}

const TOKENS: TokenResponse = {
  access_token: "a",
  token_type: "bearer",
  expires_in: 900,
  refresh_token: "r",
};
const JOB = "/candidate/jobs/job-1";

function account(role: Role): Account {
  return {
    id: "1",
    email: "u@hasoub.org",
    role,
    account_state: "Active",
    created_at: "2026-01-01T00:00:00Z",
  };
}

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

function renderSignIn(
  initial: Parameters<typeof renderWithProviders>[1] = "/sign-in",
) {
  return renderWithProviders(
    <>
      <SignInPage />
      <Where />
    </>,
    initial,
  );
}

function submit(password = "pw") {
  fireEvent.change(screen.getByLabelText("Email"), {
    target: { value: "user@hasoub.org" },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: password },
  });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

const pair = () => [
  window.sessionStorage.getItem(RETURN_STORAGE_KEY),
  window.sessionStorage.getItem(INTENT_STORAGE_KEY),
];

describe("SignInPage", () => {
  beforeEach(() => window.sessionStorage.clear());
  afterEach(async () => {
    clearSession();
    login.mockReset();
    fetchMe.mockReset();
    vi.restoreAllMocks();
    window.sessionStorage.clear();
    await act(() => i18n.changeLanguage("en"));
  });

  it("shows the uniform credential error from the backend", async () => {
    login.mockRejectedValue(apiError(401, "invalid_credentials"));
    renderWithProviders(<SignInPage />, "/sign-in");
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "user@hasoub.org" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "wrong" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Invalid email or password.",
    );
  });

  it("asks for verification when the account is unverified", async () => {
    login.mockRejectedValue(apiError(403, "verification_required"));
    renderWithProviders(<SignInPage />, "/sign-in");
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "new@hasoub.org" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "whatever" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Verify your email address before signing in.",
    );
  });

  it("renders in Arabic with a right-to-left document", async () => {
    await act(() => i18n.changeLanguage("ar"));
    renderWithProviders(<SignInPage />, "/sign-in");
    expect(
      screen.getByRole("heading", { name: "تسجيل الدخول" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("البريد الإلكتروني")).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
  });

  it("renders in Hebrew with a right-to-left document", async () => {
    await act(() => i18n.changeLanguage("he"));
    renderWithProviders(<SignInPage />, "/sign-in");
    expect(
      screen.getByRole("heading", { name: "התחברות" }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
  });

  describe("stored Return_Target and Intent", () => {
    it("keeps the pair after a failed attempt and a second attempt needs no re-selection", async () => {
      rememberReturnTarget(JOB, "request_referral");
      const before = pair();
      login.mockRejectedValueOnce(apiError(401, "invalid_credentials"));
      renderSignIn();
      submit("wrong");
      expect(
        await screen.findByRole("alert", undefined, { timeout: 2000 }),
      ).toHaveTextContent("Invalid email or password.");
      expect(pair()).toEqual(before);

      login.mockResolvedValue(TOKENS);
      fetchMe.mockResolvedValue(account("Candidate"));
      submit("right");
      await waitFor(() =>
        expect(screen.getByTestId("where")).toHaveTextContent(JOB),
      );
    });

    it("lands a Candidate on the stored target and keeps the Intent for that page", async () => {
      rememberReturnTarget("/candidate/cv", "match_my_cv");
      login.mockResolvedValue(TOKENS);
      fetchMe.mockResolvedValue(account("Candidate"));
      renderSignIn();
      submit();
      await waitFor(() =>
        expect(screen.getByTestId("where")).toHaveTextContent("/candidate/cv"),
      );
      expect(pair()[0]).toBeNull();
      expect(pair()[1]).not.toBeNull();
    });

    it.each([
      ["Referrer", "/home"],
      ["HL_Admin", "/admin"],
    ] as const)(
      "%s lands on their home and the pair is gone",
      async (role, home) => {
        rememberReturnTarget(JOB, "request_referral");
        login.mockResolvedValue(TOKENS);
        fetchMe.mockResolvedValue(account(role));
        renderSignIn();
        submit();
        await waitFor(() =>
          expect(screen.getByTestId("where")).toHaveTextContent(home),
        );
        expect(pair()).toEqual([null, null]);
      },
    );

    it("ignores a foreign target and opens the home page", async () => {
      window.sessionStorage.setItem(
        RETURN_STORAGE_KEY,
        "https://evil.example/x",
      );
      login.mockResolvedValue(TOKENS);
      fetchMe.mockResolvedValue(account("Candidate"));
      renderSignIn();
      submit();
      await waitFor(() =>
        expect(screen.getByTestId("where")).toHaveTextContent("/home"),
      );
    });

    it("sends no return_to to Google when a stored target exists", async () => {
      vi.spyOn(googleApi, "fetchAuthOptions").mockResolvedValue({
        google: true,
      });
      const start = vi
        .spyOn(googleApi, "startGoogle")
        .mockRejectedValue(new Error("stop"));
      rememberReturnTarget(JOB, "request_referral");
      renderSignIn({
        pathname: "/sign-in",
        state: { from: "/candidate/profile" },
      });
      fireEvent.click(await screen.findByTestId("google-sign-in"));
      await waitFor(() => expect(start).toHaveBeenCalled());
      expect(start.mock.calls[0]?.[0]).not.toHaveProperty("return_to");
    });
  });
});
