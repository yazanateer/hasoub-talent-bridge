/// <reference types="node" />
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import App from "@/App";
import type { Account } from "@/lib/auth/authApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import * as dashboardApi from "@/lib/dashboard/dashboardApi";
import * as referrersApi from "@/lib/referrers/referrersApi";
import * as schedulingApi from "@/lib/scheduling/schedulingApi";
import { apiError } from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();
vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));
vi.mock("@/lib/dashboard/dashboardApi");
vi.mock("@/lib/referrers/referrersApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/referrers/referrersApi")>()),
  fetchApprovalQueue: vi.fn(),
}));
vi.mock("@/lib/scheduling/schedulingApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/scheduling/schedulingApi")>()),
  fetchPendingOutcome: vi.fn(),
}));
const dashboard = vi.mocked(dashboardApi);
const referrers = vi.mocked(referrersApi);
const scheduling = vi.mocked(schedulingApi);

const ADMIN: Account = {
  id: "admin-me",
  email: "me@example.org",
  role: "HL_Admin",
  account_state: "Active",
  created_at: "2026-10-01T00:00:00Z",
} as Account;

beforeEach(() => {
  setTokens({ accessToken: "t", refreshToken: null });
  fetchMe.mockResolvedValue(ADMIN);
  dashboard.fetchRegisteredQueue.mockResolvedValue([
    {
      record_id: "r1",
      full_name: "Dana Haddad",
      waiting_since: "2026-11-20T08:00:00Z",
    },
  ]);
  referrers.fetchApprovalQueue.mockResolvedValue([
    {
      account_id: "ref-1",
      full_name: "Sara Levi",
      company_name: "Acme",
      created_at: "2026-11-21T08:00:00Z",
    } as referrersApi.ReferrerProfileAdmin,
  ]);
  scheduling.fetchPendingOutcome.mockResolvedValue([]);
  dashboard.fetchApplicationAttention.mockResolvedValue([
    {
      application_id: "app-1",
      job_id: "job-1",
      candidate_account_id: "acc-1",
      job_title: "Backend Engineer",
      candidate_name: "Omar Khalil",
      status: "Submitted",
      days: 16,
    },
  ]);
  dashboard.fetchInactiveCandidates.mockResolvedValue([
    {
      record_id: "r2",
      full_name: "Noa Levi",
      last_activity_at: null,
      days: 30,
    },
  ]);
  dashboard.fetchJobAttention.mockImplementation(async (rule) =>
    rule === "job_expiring"
      ? [
          {
            job_id: "job-9",
            title: "QA Engineer",
            company_name: "Acme",
            rule,
            days: 2,
          },
        ]
      : [],
  );
  dashboard.fetchToday.mockResolvedValue([
    {
      meeting_id: "m1",
      record_id: "r3",
      candidate_name: "Lina Saleh",
      start: "2026-11-28T21:30:00Z",
      duration_minutes: 30,
      format: "video",
      owner_admin_account_id: "admin-me",
    },
    {
      meeting_id: "m2",
      record_id: "r4",
      candidate_name: "Rami Odeh",
      start: "2026-11-28T08:00:00Z",
      duration_minutes: 45,
      format: "phone",
      owner_admin_account_id: "admin-other",
    },
  ]);
  dashboard.fetchAccount.mockResolvedValue({
    ...ADMIN,
    id: "admin-other",
    email: "rinan@example.org",
  });
});

afterEach(async () => {
  clearSession();
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("Home_Dashboard (admin-dashboard-and-analytics 1, 2, 3)", () => {
  it("shows the three queues with links to the record and the referrer", async () => {
    renderWithProviders(<App />, "/admin");

    const registered = await screen.findByTestId("queue-registered");
    expect(
      await within(registered).findByRole("link", { name: "Dana Haddad" }),
    ).toHaveAttribute("href", "/admin/candidates/r1");
    expect(within(registered).getByRole("heading")).toHaveTextContent(
      "Registered (1)",
    );
    const referrerQueue = screen.getByTestId("queue-referrers");
    expect(
      await within(referrerQueue).findByRole("link", {
        name: "Sara Levi · Acme",
      }),
    ).toHaveAttribute("href", "/admin/referrers/ref-1");
    expect(
      await screen.findByTestId("queue-write-ups-empty"),
    ).toHaveTextContent("Nothing waiting.");
  });

  it("merges the attention rules and filters them", async () => {
    renderWithProviders(<App />, "/admin");

    const list = await screen.findByTestId("attention-list");
    await waitFor(() =>
      expect(within(list).getAllByRole("listitem")).toHaveLength(3),
    );
    expect(
      within(list).getByRole("link", {
        name: "Omar Khalil · Backend Engineer",
      }),
    ).toHaveAttribute("href", "/admin/applications/app-1");
    expect(
      within(list).getByRole("link", { name: "Noa Levi" }),
    ).toHaveAttribute("href", "/admin/candidates/r2");
    expect(
      within(list).getByText("Submitted for 16 days without a change"),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByRole("combobox", { name: "Show" }), {
      target: { value: "job_expiring" },
    });
    const filtered = await screen.findByTestId("attention-list");
    expect(within(filtered).getAllByRole("listitem")).toHaveLength(1);
    expect(
      within(filtered).getByRole("link", { name: "QA Engineer · Acme" }),
    ).toHaveAttribute("href", "/admin/jobs/job-9");
  });

  it("one failed part shows unavailable and the others still render", async () => {
    dashboard.fetchInactiveCandidates.mockRejectedValue(
      apiError(503, "activity_unavailable"),
    );
    dashboard.fetchRegisteredQueue.mockRejectedValue(apiError(503, "x"));
    renderWithProviders(<App />, "/admin");

    expect(
      await screen.findByTestId("attention-unavailable-candidate_inactive"),
    ).toHaveTextContent("Candidates check unavailable.");
    expect(
      await screen.findByTestId("queue-registered-unavailable"),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("link", {
        name: "Omar Khalil · Backend Engineer",
      }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("link", { name: "Sara Levi · Acme" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("link", { name: "Lina Saleh" }),
    ).toBeInTheDocument();
  });

  it("lists today's meetings with the owner, You for the signed-in admin", async () => {
    renderWithProviders(<App />, "/admin");

    const today = await screen.findByTestId("today");
    expect(
      await within(today).findByRole("link", { name: "Lina Saleh" }),
    ).toHaveAttribute("href", "/admin/candidates/r3");
    // 21:30 UTC on 28 November is 23:30 in Israel.
    expect(today).toHaveTextContent("23:30");
    expect(today).toHaveTextContent("30 min · Video call · You");
    await waitFor(() =>
      expect(today).toHaveTextContent(
        "45 min · Phone call · rinan@example.org",
      ),
    );
  });

  it("names the format of each meeting whose write-up is due", async () => {
    // A scheduling meeting's format is { kind, detail }, unlike Today's kind-only rows.
    scheduling.fetchPendingOutcome.mockResolvedValue([
      {
        id: "m9",
        record_id: "r9",
        status: "Held",
        start: "2026-11-27T09:00:00Z",
        duration_minutes: 30,
        format: { kind: "phone", detail: "+972 50 000 0000" },
        owner_admin_account_id: "admin-me",
        cancel_reason: null,
        cancelled_by_role: null,
        reschedule_requests: [],
        outcome: null,
      },
    ] as unknown as Awaited<
      ReturnType<typeof schedulingApi.fetchPendingOutcome>
    >);
    renderWithProviders(<App />, "/admin");

    const writeUps = await screen.findByTestId("queue-write-ups");
    await waitFor(() => expect(writeUps).toHaveTextContent("Phone call"));
    expect(writeUps).not.toHaveTextContent("[object Object]");
    expect(writeUps).not.toHaveTextContent("scheduling.format");
    // The phone number is the meeting's detail; the dashboard shows the kind only.
    expect(writeUps).not.toHaveTextContent("+972");
  });

  it("shows zeros and empty states when nothing is waiting", async () => {
    dashboard.fetchRegisteredQueue.mockResolvedValue([]);
    referrers.fetchApprovalQueue.mockResolvedValue([]);
    dashboard.fetchApplicationAttention.mockResolvedValue([]);
    dashboard.fetchInactiveCandidates.mockResolvedValue([]);
    dashboard.fetchJobAttention.mockResolvedValue([]);
    dashboard.fetchToday.mockResolvedValue([]);
    renderWithProviders(<App />, "/admin");

    expect(
      await screen.findByTestId("needs-attention-empty"),
    ).toBeInTheDocument();
    expect(
      await screen.findByTestId("queue-registered-empty"),
    ).toBeInTheDocument();
    expect(screen.getByTestId("queue-registered")).toHaveTextContent(
      "Registered (0)",
    );
    expect(await screen.findByTestId("today-empty")).toBeInTheDocument();
  });

  it("renders right to left in Hebrew and Arabic", async () => {
    for (const language of ["he", "ar"]) {
      await act(() => i18n.changeLanguage(language));
      const { unmount } = renderWithProviders(<App />, "/admin");
      expect(await screen.findByTestId("needs-attention")).toBeInTheDocument();
      expect(document.documentElement.dir).toBe("rtl");
      unmount();
    }
  });
});

describe("dashboard modules are read-only (1.6, 2.9, 4.8)", () => {
  it("import no mutation hook", () => {
    const root = join(process.cwd(), "src");
    const files = [
      ...readdirSync(join(root, "lib", "dashboard")).map((f) =>
        join(root, "lib", "dashboard", f),
      ),
      ...readdirSync(join(root, "components", "dashboard")).map((f) =>
        join(root, "components", "dashboard", f),
      ),
      ...[
        "AdminPage.tsx",
        "AdminPipelinePage.tsx",
        "AdminJobsOverviewPage.tsx",
        "AdminAnalyticsPage.tsx",
      ].map((f) => join(root, "pages", f)),
    ].filter((file) => !/\.test\.tsx?$/.test(file));
    for (const file of files) {
      expect(readFileSync(file, "utf8"), file).not.toMatch(/useMutation/);
    }
  });
});
