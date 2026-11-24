import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import App from "@/App";
import * as api from "@/lib/api";
import type { Account } from "@/lib/auth/authApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();
vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));

afterEach(async () => {
  clearSession();
  fetchMe.mockReset();
  vi.restoreAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

// Rewritten for requirements 4.9 and 4.11 (design gap G10 / O6).
describe("HomePage", () => {
  it("shows the name, purpose and links to sign in and register", () => {
    renderWithProviders(<App />, "/");
    expect(
      screen.getByRole("heading", { level: 1, name: "Hasoub Talent Bridge" }),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Connecting community talent with tech careers"),
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute(
      "href",
      "/sign-in",
    );
    expect(
      screen.getByRole("link", { name: "Create an account" }),
    ).toHaveAttribute("href", "/register");
  });

  it("makes no backend request for display", () => {
    const get = vi.spyOn(api.api, "get");
    renderWithProviders(<App />, "/");
    expect(get).not.toHaveBeenCalled();
  });

  it("switches document direction to rtl for Arabic", async () => {
    renderWithProviders(<App />, "/");
    fireEvent.click(screen.getByRole("button", { name: "العربية" }));
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "جسر المواهب حاسوب",
      }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ar");
  });

  it("sends a signed-in HL_Admin to the admin landing page", async () => {
    setTokens({ accessToken: "t", refreshToken: null });
    fetchMe.mockResolvedValue({
      id: "a",
      email: "admin@example.org",
      role: "HL_Admin",
      account_state: "Active",
      created_at: "2026-10-01T00:00:00Z",
    });
    renderWithProviders(<App />, "/");
    expect(
      await screen.findByRole("heading", { name: "Admin home" }),
    ).toBeInTheDocument();
  });
});
