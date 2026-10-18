import { act, fireEvent, screen } from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import type { TokenResponse } from "@/lib/auth/authApi";
import { clearSession } from "@/lib/auth/sessionStore";
import { SignInPage } from "@/pages/SignInPage";
import { renderWithProviders } from "@/test/renderWithProviders";

const login = vi.fn<() => Promise<TokenResponse>>();

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  login: () => login(),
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

describe("SignInPage", () => {
  afterEach(async () => {
    clearSession();
    login.mockReset();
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
});
