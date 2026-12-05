import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import App from "@/App";
import type { Account, Role } from "@/lib/auth/authApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();
vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));

// Requirements 8.2-8.4, in order.
const EXPECTED: Record<Role, string[]> = {
  Candidate: [
    "Home",
    "My profile",
    "My file",
    "My CV",
    "Jobs",
    "My applications",
    "Referral requests",
    "My matches",
    "Skills to learn",
    "My one-on-one",
    "Threads",
  ],
  HL_Admin: [
    "Admin home",
    "Pipeline",
    "New registrations",
    "Review queue",
    "Candidates",
    "Scheduling",
    "Jobs",
    "Jobs overview",
    "External jobs",
    "Referrers",
    "Applications",
    "Referral requests",
    "Candidate search and ranking",
    "Community skills",
    "Analytics",
    "Deletion requests",
  ],
  Referrer: [
    "Home",
    "My profile",
    "My referral jobs",
    "Referral requests",
    "Threads",
  ],
};

afterEach(() => {
  clearSession();
  fetchMe.mockReset();
});

/** The visible label of each entry, without the unavailable reason or badge. */
function entryLabels(nav: HTMLElement): string[] {
  return within(nav)
    .getAllByRole("link")
    .map((link) => link.querySelector("span > span")?.textContent ?? "");
}

describe("navigation per Role (requirements 8.1-8.4, 8.14, 11.9, 11.10, 13.1)", () => {
  it.each(Object.keys(EXPECTED) as Role[])(
    "shows exactly the %s entries in order",
    async (role) => {
      setTokens({ accessToken: "t", refreshToken: null });
      fetchMe.mockResolvedValue({
        id: "a",
        email: "user@example.org",
        role,
        account_state: "Active",
        created_at: "2026-11-01T00:00:00Z",
      });
      renderWithProviders(<App />, "/account");
      const nav = await screen.findByRole("navigation", {
        name: "Main navigation",
      });
      const labels = entryLabels(nav);
      expect(labels).toEqual(EXPECTED[role]);
      for (const other of Object.keys(EXPECTED) as Role[]) {
        if (other === role) continue;
        const foreign = EXPECTED[other].filter(
          (label) => !EXPECTED[role].includes(label),
        );
        for (const label of foreign) expect(labels).not.toContain(label);
      }
      // 8.14 as amended by admin-dashboard-and-analytics: the pipeline and
      // analytics pages are HL_Admin's only.
      if (role !== "HL_Admin") {
        for (const label of labels) {
          expect(label).not.toMatch(/dashboard|pipeline|analytics/i);
        }
      }
    },
  );
});
