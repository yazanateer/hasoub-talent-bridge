import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import i18n from "@/i18n";
import App from "@/App";
import type { Account } from "@/lib/auth/authApi";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import * as candidatesApi from "@/lib/candidates/candidatesApi";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));
vi.mock("@/lib/candidates/candidatesApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/candidates/candidatesApi")>()),
  fetchOwnRecord: vi.fn(),
}));
vi.mock("@/lib/applications/applicationsApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/applications/applicationsApi")
  >()),
  fetchAdminApplications: vi.fn(),
  fetchOwnApplications: vi.fn(),
}));

function signIn(role: Account["role"]) {
  setTokens({ accessToken: "t", refreshToken: null });
  fetchMe.mockResolvedValue({
    id: "acc-1",
    email: "user@example.org",
    role,
    account_state: "Active",
    created_at: "2026-10-17T00:00:00Z",
  });
}

afterEach(async () => {
  clearSession();
  vi.resetAllMocks();
  await i18n.changeLanguage("en");
});

async function renderAsCandidate(path = "/candidate/applications") {
  signIn("Candidate");
  vi.mocked(candidatesApi.fetchOwnRecord).mockResolvedValue(null);
  vi.mocked(applicationsApi.fetchOwnApplications).mockResolvedValue({
    items: [],
    next_cursor: null,
  });
  const view = renderWithProviders(<App />, path);
  await screen.findByRole("navigation", { name: "Main navigation" });
  return view;
}

describe("AppShell (requirements 5, 8.12)", () => {
  it("puts the skip link first and moves focus to main on activation", async () => {
    await renderAsCandidate();
    const skip = screen.getByRole("link", { name: "Skip to main content" });
    const focusables = document.querySelectorAll<HTMLElement>(
      "a[href], button, input, select, textarea, [tabindex]:not([tabindex='-1'])",
    );
    expect(focusables[0]).toBe(skip);
    fireEvent.click(skip);
    expect(document.getElementById("main-content")).toHaveFocus();
  });

  it("has header, navigation and one main landmark", async () => {
    await renderAsCandidate();
    expect(screen.getByRole("banner")).toBeInTheDocument();
    expect(document.getElementById("main-content")?.tagName).toBe("MAIN");
    const nav = screen.getByRole("navigation", { name: "Main navigation" });
    const current = nav.querySelectorAll("[aria-current='page']");
    expect(current).toHaveLength(1);
    expect(current[0]).toHaveTextContent("My applications");
  });

  it("marks the Candidate's browsing entries unavailable with a reason", async () => {
    await renderAsCandidate();
    const nav = screen.getByRole("navigation", { name: "Main navigation" });
    const jobs = within(nav).getByRole("link", { name: /^Jobs/ });
    await waitFor(() =>
      expect(jobs).toHaveAccessibleDescription(
        "Available once you are approved",
      ),
    );
    expect(jobs).toHaveAttribute("href", "/candidate/jobs");
  });

  it("opens the narrow menu and returns focus to the control on Escape", async () => {
    await renderAsCandidate();
    const menu = screen.getByRole("button", { name: "Open navigation menu" });
    menu.focus();
    fireEvent.click(menu);
    const dialog = await screen.findByRole("dialog");
    expect(
      within(dialog).getByRole("link", { name: "My profile" }),
    ).toBeInTheDocument();
    fireEvent.keyDown(dialog, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(menu).toHaveFocus());
  });

  it("shows email and Role in the account menu", async () => {
    await renderAsCandidate();
    fireEvent.click(screen.getByRole("button", { name: "Account menu" }));
    const menu = await screen.findByRole("menu");
    expect(within(menu).getByText("user@example.org")).toBeInTheDocument();
    expect(within(menu).getByText("Candidate")).toBeInTheDocument();
    expect(
      within(menu).getByRole("menuitem", { name: "Sign out" }),
    ).toBeInTheDocument();
  });

  it("switches direction and labels when Arabic is chosen", async () => {
    await renderAsCandidate();
    fireEvent.click(screen.getByRole("button", { name: "العربية" }));
    await waitFor(() => expect(document.documentElement.dir).toBe("rtl"));
    expect(document.documentElement.lang).toBe("ar");
    expect(screen.getByRole("button", { name: "العربية" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(document.title).toContain("طلباتي");
  });

  it("shows not-authorized inside the shell without requesting the page", async () => {
    await renderAsCandidate("/admin/applications");
    expect(
      await screen.findByRole("heading", { name: "Not authorized" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("navigation", { name: "Main navigation" }),
    ).toBeInTheDocument();
    expect(applicationsApi.fetchAdminApplications).not.toHaveBeenCalled();
  });
});
