import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import App from "@/App";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import type { Account } from "@/lib/auth/authApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import { adminDetail } from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));
vi.mock("@/lib/applications/applicationsApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/applications/applicationsApi")
  >()),
  fetchOwnApplications: vi.fn(),
  fetchAdminApplications: vi.fn(),
  fetchAdminApplication: vi.fn(),
}));
const api = vi.mocked(applicationsApi);

const ROUTES = [
  "/candidate/applications",
  "/admin/applications",
  "/admin/applications/app-1",
] as const;

function signIn(role: Account["role"]) {
  setTokens({ accessToken: "t", refreshToken: null });
  fetchMe.mockResolvedValue({
    id: "acc-1",
    email: "user@hasoub.org",
    role,
    account_state: "Active",
    created_at: "2026-10-17T00:00:00Z",
  });
}

afterEach(() => {
  clearSession();
  fetchMe.mockReset();
  vi.resetAllMocks();
});

describe("application routes (applications-external-flow 14.11)", () => {
  it.each(ROUTES)("turns a Referrer away from %s", async (path) => {
    signIn("Referrer");
    renderWithProviders(<App />, path);

    expect(
      await screen.findByRole("heading", { name: "Not authorized" }),
    ).toBeInTheDocument();
    // No application control or candidate detail was rendered or even fetched.
    expect(screen.queryByTestId("application-status")).not.toBeInTheDocument();
    expect(api.fetchOwnApplications).not.toHaveBeenCalled();
    expect(api.fetchAdminApplications).not.toHaveBeenCalled();
    expect(api.fetchAdminApplication).not.toHaveBeenCalled();
  });

  it.each(ROUTES)(
    "sends a signed-out visitor to sign-in from %s",
    async (path) => {
      renderWithProviders(<App />, path);
      expect(
        await screen.findByRole("heading", { name: /sign in/i }),
      ).toBeInTheDocument();
      expect(fetchMe).not.toHaveBeenCalled();
    },
  );

  it("lets a Candidate open the candidate view but not the admin views", async () => {
    signIn("Candidate");
    api.fetchOwnApplications.mockResolvedValue({
      items: [],
      next_cursor: null,
    });
    const candidate = renderWithProviders(<App />, ROUTES[0]);
    expect(
      await screen.findByRole("heading", { name: "My applications" }),
    ).toBeInTheDocument();
    candidate.unmount();

    for (const path of ROUTES.slice(1)) {
      const view = renderWithProviders(<App />, path);
      expect(
        await screen.findByRole("heading", { name: "Not authorized" }),
      ).toBeInTheDocument();
      view.unmount();
    }
    expect(api.fetchAdminApplications).not.toHaveBeenCalled();
  });

  it("lets an HL_Admin open the admin views but not the candidate view", async () => {
    signIn("HL_Admin");
    api.fetchAdminApplications.mockResolvedValue({
      items: [],
      next_cursor: null,
      active_count: 0,
    });
    api.fetchAdminApplication.mockResolvedValue(adminDetail());

    const list = renderWithProviders(<App />, ROUTES[1]);
    expect(
      await screen.findByRole("heading", { name: "Applications" }),
    ).toBeInTheDocument();
    list.unmount();

    const detail = renderWithProviders(<App />, ROUTES[2]);
    expect(
      await screen.findByRole("heading", { name: "Application" }),
    ).toBeInTheDocument();
    detail.unmount();

    renderWithProviders(<App />, ROUTES[0]);
    expect(
      await screen.findByRole("heading", { name: "Not authorized" }),
    ).toBeInTheDocument();
    expect(api.fetchOwnApplications).not.toHaveBeenCalled();
  });
});
