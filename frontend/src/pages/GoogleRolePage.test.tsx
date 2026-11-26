import { act, fireEvent, screen } from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import type { Account } from "@/lib/auth/authApi";
import type { GoogleOutcome } from "@/lib/auth/googleApi";
import { googleLanding } from "@/lib/auth/googleLanding";
import { clearSession, getTokens } from "@/lib/auth/sessionStore";
import { GoogleRolePage } from "@/pages/GoogleRolePage";
import { Landed } from "@/test/googleTestUtils";
import { renderWithProviders } from "@/test/renderWithProviders";

const api = vi.hoisted(() => ({
  choose: vi.fn<(input: unknown) => Promise<GoogleOutcome>>(),
  me: vi.fn<() => Promise<Account>>(),
}));

vi.mock("@/lib/auth/googleApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/googleApi")>()),
  chooseGoogleRole: (input: unknown) => api.choose(input),
}));

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => api.me(),
}));

function account(role: Account["role"]): Account {
  return {
    id: "acc-1",
    email: "lina@example.org",
    role,
    account_state: "Active",
    created_at: "2026-11-27T00:00:00Z",
  };
}

const SESSION: GoogleOutcome = {
  outcome: "session",
  token: {
    access_token: "access",
    token_type: "bearer",
    expires_in: 900,
    refresh_token: "refresh",
  },
  new_account: true,
  return_to: null,
  ticket: null,
  name: null,
};

function openWith(state: unknown) {
  // A history entry that carries router state, like the callback's navigate.
  return renderWithProviders(
    <Routes>
      <Route path="/start" element={<Landed />} />
      <Route path="/auth/google/role" element={<GoogleRolePage />} />
      <Route path="*" element={<Landed />} />
    </Routes>,
    { pathname: "/auth/google/role", state },
  );
}

beforeEach(() => {
  api.me.mockResolvedValue(account("Referrer"));
  api.choose.mockResolvedValue(SESSION);
});

afterEach(async () => {
  vi.clearAllMocks();
  clearSession();
  await act(() => i18n.changeLanguage("en"));
});

describe("GoogleRolePage (google-sign-in 3.2, 3.3)", () => {
  it("needs the one-time ticket, else it returns to sign-in", async () => {
    openWith(null);

    expect((await screen.findByTestId("landed")).textContent).toBe("/sign-in");
  });

  it("offers Candidate and Referrer only", () => {
    openWith({ ticket: "t-1", name: "Lina" });

    const radios = screen.getAllByRole("radio");
    expect(radios.map((radio) => (radio as HTMLInputElement).value)).toEqual([
      "Candidate",
      "Referrer",
    ]);
    expect(screen.queryByText(/admin/i)).toBeNull();
  });

  it("asks for a Role before sending anything", async () => {
    openWith({ ticket: "t-1" });

    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(
      await screen.findByText("Choose how you are joining."),
    ).toBeInTheDocument();
    expect(api.choose).not.toHaveBeenCalled();
  });

  it("creates the Account with the chosen Role and opens the session", async () => {
    openWith({ ticket: "t-1" });

    fireEvent.click(screen.getByRole("radio", { name: /Referrer/ }));
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect((await screen.findByTestId("landed")).textContent).toBe("/home");
    expect(api.choose).toHaveBeenCalledWith({
      ticket: "t-1",
      role: "Referrer",
    });
    expect(getTokens()).toEqual({
      accessToken: "access",
      refreshToken: "refresh",
    });
  });

  it("explains a used or expired ticket in plain words", async () => {
    const config = { headers: new AxiosHeaders() };
    api.choose.mockRejectedValue(
      new AxiosError("failed", "400", config, null, {
        status: 400,
        statusText: "",
        headers: {},
        config,
        data: {
          error: { code: "google_sign_in_failed", message: "technical" },
        },
      }),
    );
    openWith({ ticket: "t-1" });

    fireEvent.click(screen.getByRole("radio", { name: /Candidate/ }));
    fireEvent.click(screen.getByRole("button", { name: "Continue" }));

    expect(
      await screen.findByText(/Signing in with Google did not work/),
    ).toBeInTheDocument();
    expect(screen.queryByText("technical")).toBeNull();
    expect(getTokens()).toBeNull();
  });
});

describe("googleLanding (google-sign-in 3.5, 3.7)", () => {
  it("sends a new Candidate to the registration form with the name", () => {
    expect(
      googleLanding(account("Candidate"), {
        new_account: true,
        return_to: null,
        name: "Lina",
      }),
    ).toEqual({
      to: "/candidate/register",
      state: { prefillName: "Lina" },
    });
    expect(
      googleLanding(account("Candidate"), {
        new_account: true,
        return_to: null,
        name: null,
      }),
    ).toEqual({
      to: "/candidate/register",
    });
  });

  it("lands everyone else like a password sign-in", () => {
    expect(
      googleLanding(account("Referrer"), {
        new_account: true,
        return_to: null,
        name: "R",
      }).to,
    ).toBe("/home");
    expect(
      googleLanding(account("HL_Admin"), {
        new_account: false,
        return_to: null,
        name: null,
      }).to,
    ).toBe("/admin");
    expect(
      googleLanding(account("Candidate"), {
        new_account: false,
        return_to: "/candidate/jobs",
        name: null,
      }).to,
    ).toBe("/candidate/jobs");
    // A page the Role may not open falls back to its landing page.
    expect(
      googleLanding(account("Candidate"), {
        new_account: false,
        return_to: "/admin",
        name: null,
      }).to,
    ).toBe("/home");
  });
});
