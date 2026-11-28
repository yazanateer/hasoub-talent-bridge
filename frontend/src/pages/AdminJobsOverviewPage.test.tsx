import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import AdminJobsOverviewPage from "@/pages/AdminJobsOverviewPage";
import * as dashboardApi from "@/lib/dashboard/dashboardApi";
import type { JobsOverviewRow } from "@/lib/dashboard/types";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/dashboard/dashboardApi");
const api = vi.mocked(dashboardApi);

function row(extra: Partial<JobsOverviewRow>): JobsOverviewRow {
  return {
    job_id: "job-1",
    title: "Backend Engineer",
    company_name: "Acme",
    source: "HL_Posted",
    status: "Open",
    expired: false,
    posted_by_name: null,
    expiry_date: "2026-12-31",
    interested: 3,
    submitted: 1,
    ...extra,
  };
}

beforeEach(() => {
  api.fetchJobsOverview.mockResolvedValue({
    counts_available: true,
    rows: [
      row({}),
      row({
        job_id: "job-2",
        title: "Platform Engineer",
        source: "Referral",
        posted_by_name: "Sara Levi",
        expired: true,
        interested: 0,
        submitted: 0,
      }),
    ],
  });
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("Jobs_View (admin-dashboard-and-analytics 5)", () => {
  it("lists every job with counts, the expired mark and a link to the ranking", async () => {
    renderWithProviders(<AdminJobsOverviewPage />);
    const rows = await screen.findAllByTestId("jobs-overview-row");
    expect(rows).toHaveLength(2);
    expect(
      within(rows[0]!).getByRole("link", { name: "Backend Engineer" }),
    ).toHaveAttribute("href", "/admin/jobs/job-1/ranking");
    expect(within(rows[0]!).queryByTestId("expired-mark")).toBeNull();
    expect(within(rows[1]!).getByTestId("expired-mark")).toHaveTextContent(
      "Expired",
    );
    expect(rows[1]).toHaveTextContent("Referral · Sara Levi");
    expect(rows[0]).toHaveTextContent("3");
  });

  it("sends the filters and the sort to the server", async () => {
    renderWithProviders(<AdminJobsOverviewPage />);
    await screen.findAllByTestId("jobs-overview-row");
    fireEvent.change(screen.getByLabelText("Source"), {
      target: { value: "Referral" },
    });
    fireEvent.change(screen.getByLabelText("Status"), {
      target: { value: "Open" },
    });
    fireEvent.change(screen.getByLabelText("Sort by"), {
      target: { value: "submitted" },
    });
    await waitFor(() =>
      expect(api.fetchJobsOverview).toHaveBeenLastCalledWith({
        sort: "submitted",
        source: "Referral",
        status: "Open",
      }),
    );
  });

  it("turns count sorts off and shows dashes when counts are unavailable", async () => {
    api.fetchJobsOverview.mockResolvedValue({
      counts_available: false,
      rows: [row({ interested: null, submitted: null })],
    });
    renderWithProviders(<AdminJobsOverviewPage />);
    expect(await screen.findByTestId("counts-unavailable")).toBeInTheDocument();
    const [only] = await screen.findAllByTestId("jobs-overview-row");
    expect(only).toHaveTextContent("—");
    const sort = screen.getByLabelText("Sort by");
    expect(
      within(sort).getByRole("option", { name: "Interested" }),
    ).toBeDisabled();
    expect(
      within(sort).getByRole("option", { name: "Expiry date" }),
    ).not.toBeDisabled();
  });
});
