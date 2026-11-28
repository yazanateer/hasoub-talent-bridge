import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import AdminAnalyticsPage from "@/pages/AdminAnalyticsPage";
import * as csv from "@/lib/dashboard/csv";
import * as dashboardApi from "@/lib/dashboard/dashboardApi";
import type { CandidateAnalytics } from "@/lib/dashboard/types";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/dashboard/dashboardApi");
vi.mock("@/lib/dashboard/csv", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/dashboard/csv")>()),
  downloadCsv: vi.fn(),
}));
const api = vi.mocked(dashboardApi);
const download = vi.mocked(csv.downloadCsv);

const ANALYTICS: CandidateAnalytics = {
  period: { start: "2026-09-01", end: "2026-11-28" },
  by_state: {
    Registered: 4,
    Under_Review: 2,
    One_on_One_Scheduled: 1,
    Approved_Active: 7,
    Placed: 3,
    Declined: 1,
  },
  placed_per_month: [
    { month: "2026-09", placed: 2 },
    { month: "2026-10", placed: 0 },
    { month: "2026-11", placed: 1 },
  ],
  median_days_to_placed: 20.5,
  placements_in_period: 3,
};

/** The rows a panel renders: each bar's label and printed value, from its hidden table. */
function renderedRows(testId: string): string[][] {
  const table = screen.getByTestId(testId).querySelector("table")!;
  return [...table.querySelectorAll("tr")].map((tr) =>
    [...tr.querySelectorAll("th,td")].map((cell) => cell.textContent ?? ""),
  );
}

beforeEach(() => {
  api.fetchCandidateAnalytics.mockResolvedValue(ANALYTICS);
  api.fetchApplicationStatusCounts.mockResolvedValue({
    active: { Interested: 5, Submitted: 3, Interviewing: 1, Offer: 0 },
    closed: { Hired: 2, Rejected: 4, Withdrawn: 1, Declined_By_Candidate: 0 },
    stale: 6,
  });
  api.fetchReferralRanking.mockResolvedValue([
    {
      job_id: "j1",
      title: '=HYPERLINK("x")',
      company_name: "Acme, Ltd",
      submitted: 4,
    },
    { job_id: "j2", title: "QA Engineer", company_name: "Beta", submitted: 1 },
  ]);
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

async function exported(panelTestId: string): Promise<string[][]> {
  download.mockClear();
  const panel = await screen.findByTestId(panelTestId);
  fireEvent.click(within(panel).getByRole("button", { name: "Export CSV" }));
  expect(download).toHaveBeenCalledTimes(1);
  return download.mock.calls[0]![1] as string[][];
}

describe("Analytics_View (admin-dashboard-and-analytics 6)", () => {
  it("asks for the last twelve months by default", async () => {
    renderWithProviders(<AdminAnalyticsPage />);
    await screen.findByTestId("bars-by-state");
    const [from, to] = api.fetchCandidateAnalytics.mock.calls[0]!;
    expect(from).toMatch(/^\d{4}-\d{2}-01$/);
    const months =
      (Number(to.slice(0, 4)) - Number(from.slice(0, 4))) * 12 +
      Number(to.slice(5, 7)) -
      Number(from.slice(5, 7));
    expect(months).toBe(11);
  });

  it("prints every figure as text, Stale apart, and the median", async () => {
    renderWithProviders(<AdminAnalyticsPage />);
    const states = await screen.findByTestId("bars-by-state");
    expect(states).toHaveTextContent("Approved");
    expect(states).toHaveTextContent("7");
    const applications = await screen.findByTestId("bars-applications");
    const rows = renderedRows("bars-applications");
    expect(rows.at(-1)).toEqual(["Stale", "6"]);
    expect(applications).toHaveTextContent("Interested");
    expect(await screen.findByTestId("median")).toHaveTextContent("20.5");
  });

  it("each export serialises exactly the rendered rows", async () => {
    renderWithProviders(<AdminAnalyticsPage />);
    await screen.findByTestId("bars-placements");

    const placements = await exported("analytics-placements");
    expect(placements).toEqual(renderedRows("bars-placements"));
    expect(placements.slice(1)).toEqual([
      ["2026-09", "2"],
      ["2026-10", "0"],
      ["2026-11", "1"],
    ]);
    expect(await exported("analytics-by-state")).toEqual(
      renderedRows("bars-by-state"),
    );
    expect(await exported("analytics-applications")).toEqual(
      renderedRows("bars-applications"),
    );
    const referrals = await exported("analytics-referrals");
    expect(referrals.slice(1)).toEqual([
      ['=HYPERLINK("x")', "Acme, Ltd", "4"],
      ["QA Engineer", "Beta", "1"],
    ]);
    // Neutralised when written: the file never starts a cell with "=".
    expect(csv.toCsv(referrals)).toContain("'=HYPERLINK");
  });

  it("says when there are not enough placements for a median", async () => {
    api.fetchCandidateAnalytics.mockResolvedValue({
      ...ANALYTICS,
      median_days_to_placed: null,
    });
    renderWithProviders(<AdminAnalyticsPage />);
    expect(await screen.findByTestId("median")).toHaveTextContent(
      "Not enough placements yet to show a median.",
    );
  });

  it("renders right to left in Hebrew", async () => {
    await act(() => i18n.changeLanguage("he"));
    renderWithProviders(<AdminAnalyticsPage />);
    expect(
      await screen.findByRole("heading", { level: 1, name: "נתונים" }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
  });
});
