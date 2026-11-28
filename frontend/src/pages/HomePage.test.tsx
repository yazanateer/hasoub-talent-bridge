import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import App from "@/App";
import type { Account } from "@/lib/auth/authApi";
import * as publicJobsApi from "@/lib/jobs/publicJobsApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();
vi.mock("@/lib/jobs/publicJobsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobs/publicJobsApi")>()),
  fetchPublicJobs: vi.fn(),
}));
const publicJobs = vi.mocked(publicJobsApi);
vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));

beforeEach(() => {
  publicJobs.fetchPublicJobs.mockResolvedValue({
    items: [],
    next_cursor: null,
  });
});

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

  it("asks only for the public job list and shows it (public-job-board 1.1)", async () => {
    publicJobs.fetchPublicJobs.mockResolvedValue({
      items: [
        {
          id: "job-1",
          title: "Backend Engineer",
          company_name: "Acme",
          location: "Haifa",
          is_remote: false,
          seniority: "Mid",
          expiry_date: "2026-12-31",
          referral_available: true,
        },
      ],
      next_cursor: null,
    });
    renderWithProviders(<App />, "/");
    expect(
      await screen.findByRole("link", { name: "Backend Engineer" }),
    ).toHaveAttribute("href", "/jobs/job-1");
    expect(screen.getByTestId("referral-available")).toBeInTheDocument();
    expect(publicJobs.fetchPublicJobs).toHaveBeenCalledTimes(1);
    expect(publicJobs.fetchPublicJobs).toHaveBeenCalledWith({}, null);
    expect(fetchMe).not.toHaveBeenCalled();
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
