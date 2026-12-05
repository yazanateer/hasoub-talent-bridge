import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as externalJobsApi from "@/lib/externalJobs/externalJobsApi";
import AdminExternalReviewQueuePage from "@/pages/AdminExternalReviewQueuePage";
import { company, reviewItem, summary } from "@/test/externalJobFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/externalJobs/externalJobsApi", async (original) => ({
  ...(await original<typeof externalJobsApi>()),
  fetchReviewQueue: vi.fn(),
  fetchReviewCount: vi.fn(),
  fetchNeedsProcessing: vi.fn(),
  fetchCompanies: vi.fn(),
  retryNormalization: vi.fn(),
}));
const api = vi.mocked(externalJobsApi);

beforeEach(() => {
  api.fetchCompanies.mockResolvedValue([company()]);
  api.fetchReviewCount.mockResolvedValue(2);
  api.fetchReviewQueue.mockResolvedValue({
    items: [
      summary(),
      summary({
        id: "ver-2",
        title: "مهندس/ة واجهات أمامية",
        kind: "change",
        duplicate_strength: "strong",
        has_warnings: true,
      }),
    ],
    next_cursor: null,
  });
  api.fetchNeedsProcessing.mockResolvedValue([
    {
      id: "ver-9",
      external_job_id: "ej-9",
      title: "QA Engineer",
      company: "Acme",
      provider: "greenhouse",
      normalization_status: "Failed",
      normalization_attempts: 3,
      needs_manual_retry: true,
      created_at: "2026-12-01T09:00:00Z",
    },
  ]);
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("Review queue (external-job-feed 19.1)", () => {
  it("shows the count and the columns of Requirement 15.2", async () => {
    renderWithProviders(<AdminExternalReviewQueuePage />);
    const rows = await screen.findAllByTestId("review-queue-row");
    expect(await screen.findByTestId("review-count")).toHaveTextContent(
      "Waiting for review: 2",
    );
    expect(
      within(rows[0]!).getByRole("link", { name: "Backend Engineer" }),
    ).toHaveAttribute("href", "/admin/external-jobs/review/ver-1");
    for (const text of [
      "Acme",
      "Greenhouse",
      "Haifa",
      "New",
      "None",
      "No warnings",
    ]) {
      expect(rows[0]).toHaveTextContent(text);
    }
    expect(rows[1]).toHaveTextContent("Change");
    expect(within(rows[1]!).getByTestId("duplicate-flag")).toHaveTextContent(
      "Strong duplicate",
    );
    expect(within(rows[1]!).getByTestId("has-warnings")).toHaveTextContent(
      "Has warnings",
    );
    const headers = within(screen.getByTestId("review-queue"))
      .getAllByRole("columnheader")
      .map((h) => h.textContent);
    expect(headers).toEqual([
      "Title",
      "Company",
      "Provider",
      "Location",
      "Kind",
      "First seen",
      "Duplicate",
      "Warnings",
    ]);
  });

  it("sends each filter to the server and resets them", async () => {
    renderWithProviders(<AdminExternalReviewQueuePage />);
    await screen.findAllByTestId("review-queue-row");
    const search = screen.getByRole("search");
    await waitFor(() =>
      expect(
        within(within(search).getByLabelText("Company")).getAllByRole("option"),
      ).toHaveLength(2),
    );
    fireEvent.change(within(search).getByLabelText("Company"), {
      target: { value: "co-1" },
    });
    fireEvent.change(within(search).getByLabelText("Provider"), {
      target: { value: "greenhouse" },
    });
    fireEvent.change(within(search).getByLabelText("Kind"), {
      target: { value: "change" },
    });
    fireEvent.change(within(search).getByLabelText("Duplicate"), {
      target: { value: "strong" },
    });
    fireEvent.change(within(search).getByLabelText("Warnings"), {
      target: { value: "yes" },
    });
    await waitFor(() =>
      expect(api.fetchReviewQueue).toHaveBeenLastCalledWith(
        {
          company_id: "co-1",
          provider: "greenhouse",
          kind: "change",
          duplicate_strength: "strong",
          has_warnings: true,
        },
        null,
      ),
    );
    fireEvent.click(
      within(search).getByRole("button", { name: "Reset filters" }),
    );
    await waitFor(() =>
      expect(api.fetchReviewQueue).toHaveBeenLastCalledWith({}, null),
    );
  });

  it("lists jobs that need processing and retries one", async () => {
    api.retryNormalization.mockResolvedValue(reviewItem({ id: "ver-9" }));
    renderWithProviders(<AdminExternalReviewQueuePage />);
    const [row] = await screen.findAllByTestId("needs-processing-row");
    expect(row).toHaveTextContent("Processing failed (attempts: 3)");
    fireEvent.click(within(row!).getByRole("button", { name: "Retry" }));
    await waitFor(() =>
      expect(api.retryNormalization).toHaveBeenCalledWith("ver-9"),
    );
    expect(
      await screen.findByText("Processing was started again."),
    ).toBeInTheDocument();
  });

  it("announces a decision and offers the next item", async () => {
    renderWithProviders(<AdminExternalReviewQueuePage />, {
      pathname: "/admin/external-jobs/review",
      state: { decision: "approved", title: "Data Analyst" },
    });
    const announcement = await screen.findByTestId("decision-announcement");
    expect(announcement).toHaveAttribute("role", "status");
    expect(announcement).toHaveTextContent("Approved: Data Analyst.");
    expect(await screen.findByTestId("next-item")).toHaveAttribute(
      "href",
      "/admin/external-jobs/review/ver-1",
    );
  });

  it("shows the empty state", async () => {
    api.fetchReviewQueue.mockResolvedValue({ items: [], next_cursor: null });
    renderWithProviders(<AdminExternalReviewQueuePage />);
    expect(
      await screen.findByText("Nothing is waiting for review."),
    ).toBeInTheDocument();
  });
});
