import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as externalJobsApi from "@/lib/externalJobs/externalJobsApi";
import AdminExternalReviewDetailPage from "@/pages/AdminExternalReviewDetailPage";
import { reviewItem } from "@/test/externalJobFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/externalJobs/externalJobsApi", async (original) => ({
  ...(await original<typeof externalJobsApi>()),
  fetchReviewItem: vi.fn(),
  approveReviewItem: vi.fn(),
  rejectReviewItem: vi.fn(),
}));
const api = vi.mocked(externalJobsApi);

function conflict(code: string, current_status?: string): AxiosError {
  return new AxiosError("failed", "ERR", undefined, undefined, {
    status: 409,
    statusText: "",
    headers: {},
    config: { headers: new AxiosHeaders() },
    data: { error: { code, current_status } },
  });
}

function QueueProbe() {
  const state = useLocation().state as { decision?: string } | null;
  return <p data-testid="queue">{`queue:${state?.decision ?? ""}`}</p>;
}

function renderDetail() {
  return renderWithProviders(
    <Routes>
      <Route
        path="/admin/external-jobs/review/:reviewItemId"
        element={<AdminExternalReviewDetailPage />}
      />
      <Route path="/admin/external-jobs/review" element={<QueueProbe />} />
    </Routes>,
    "/admin/external-jobs/review/ver-1",
  );
}

beforeEach(() => {
  api.fetchReviewItem.mockResolvedValue(reviewItem());
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("Review detail (external-job-feed 19.2)", () => {
  it("shows the proposed job beside its source, with evidence, confidence and provenance", async () => {
    renderDetail();
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Backend Engineer",
      }),
    ).toBeInTheDocument();
    const normalized = screen.getByTestId("normalized-job");
    expect(
      within(normalized).getByTestId("normalized-location"),
    ).toHaveTextContent("Haifa");
    expect(normalized).toHaveTextContent("Confidence: 95%");
    // The evidence is the exact source span, as text.
    expect(
      within(normalized).getAllByText("PostgreSQL", { selector: "blockquote" }),
    ).toHaveLength(1);
    expect(screen.getByTestId("source-content")).toHaveTextContent(
      "Full-time, Mid-level.",
    );
    const link = within(screen.getByTestId("provenance")).getByTestId(
      "canonical-source-url",
    );
    expect(link).toHaveAttribute("href", "https://jobs.example.com/acme/1001");
    expect(link).toHaveAttribute("target", "_blank");
    expect(link).toHaveAttribute("rel", "noopener noreferrer");
    expect(link).toHaveAttribute("referrerpolicy", "no-referrer");
  });

  it("renders source markup as text, never as HTML", async () => {
    api.fetchReviewItem.mockResolvedValue(
      reviewItem({ source_content: "<img src=x onerror=alert(1)><b>Bold</b>" }),
    );
    renderDetail();
    const source = await screen.findByTestId("source-content");
    expect(source.querySelector("img, b")).toBeNull();
    expect(source).toHaveTextContent("<b>Bold</b>");
  });

  it("shows duplicate flags, warnings and the differences of a change review", async () => {
    api.fetchReviewItem.mockResolvedValue(
      reviewItem({
        review_kind: "change",
        linked_job_id: "job-1",
        duplicate_flags: [
          {
            id: "df-1",
            strength: "possible",
            other_kind: "job",
            other_id: "job-7",
            other_title: "Backend Developer",
            other_company: "Acme",
            other_status: "Open",
            signals: ["title", "location"],
            confirmed: false,
          },
        ],
        differences_from_last_decision: [
          {
            field: "description",
            before: "Build APIs.",
            after: "Build APIs and queues.",
          },
        ],
        differences_from_linked_job: [
          {
            field: "required_skills",
            before: ["Python"],
            after: ["Python", "Go"],
          },
        ],
        normalized_job: {
          ...reviewItem().normalized_job!,
          warnings: ["instruction_like_content", "skills_dropped:too_long"],
        },
      }),
    );
    renderDetail();
    const flags = await screen.findByTestId("duplicate-flags");
    expect(within(flags).getByTestId("duplicate-flag")).toHaveTextContent(
      "Possible duplicate",
    );
    expect(
      within(flags).getByRole("link", { name: "Backend Developer" }),
    ).toHaveAttribute("href", "/admin/jobs/job-7");
    expect(flags).toHaveTextContent("Matched on: Same title, Same location");
    const warnings = screen.getAllByTestId("normalization-warning");
    expect(warnings[0]).toHaveTextContent("instruction-like wording");
    expect(warnings[1]).toHaveTextContent(
      "A value was removed from Skills: too long.",
    );
    expect(screen.getByTestId("diff-last-decision")).toHaveTextContent(
      "Build APIs and queues.",
    );
    expect(screen.getByTestId("diff-linked-job")).toHaveTextContent("Go");
  });

  it("lays the page out right to left in Arabic and keeps the URL readable", async () => {
    await act(() => i18n.changeLanguage("ar"));
    api.fetchReviewItem.mockResolvedValue(
      reviewItem({
        normalized_job: {
          ...reviewItem().normalized_job!,
          title: {
            value: "مهندس/ة Backend",
            evidence: null,
            confidence: 0.9,
            warnings: [],
          },
        },
      }),
    );
    renderDetail();
    expect(document.documentElement).toHaveAttribute("dir", "rtl");
    const heading = await screen.findByRole("heading", { level: 1 });
    expect(heading.querySelector("[dir='auto']")).toHaveTextContent(
      "مهندس/ة Backend",
    );
    expect(screen.getByText("نص المصدر")).toBeInTheDocument();
    const url = within(screen.getByTestId("provenance")).getByText(
      "https://jobs.example.com/acme/1001",
    );
    expect(url).toHaveAttribute("dir", "ltr");
    expect(
      screen.getByTestId("source-content").querySelector("[dir='auto']"),
    ).not.toBeNull();
  });
});

describe("Approve and reject (external-job-feed 19.3)", () => {
  it("makes each needs-value field a required input", async () => {
    api.fetchReviewItem.mockResolvedValue(
      reviewItem({
        needs_value: ["employment_type", "seniority"],
        normalized_job: {
          ...reviewItem().normalized_job!,
          employment_type: {
            value: null,
            evidence: null,
            confidence: 0,
            warnings: [],
          },
          seniority: {
            value: null,
            evidence: null,
            confidence: 0,
            warnings: [],
          },
        },
      }),
    );
    api.approveReviewItem.mockResolvedValue(
      reviewItem({ review_status: "Approved" }),
    );
    renderDetail();
    const employment = await screen.findByLabelText(/Employment type/);
    expect(employment).toHaveAttribute("aria-required", "true");
    fireEvent.click(
      screen.getByRole("button", { name: "Approve and publish" }),
    );
    expect(await screen.findAllByText("This field is required.")).toHaveLength(
      2,
    );
    expect(api.approveReviewItem).not.toHaveBeenCalled();
    fireEvent.change(employment, { target: { value: "Full_Time" } });
    fireEvent.change(screen.getByLabelText(/Seniority/), {
      target: { value: "Senior" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Approve and publish" }),
    );
    await waitFor(() =>
      expect(api.approveReviewItem).toHaveBeenCalledWith("ver-1", {
        employment_type: "Full_Time",
        seniority: "Senior",
      }),
    );
    expect(await screen.findByTestId("queue")).toHaveTextContent(
      "queue:approved",
    );
  });

  it("sends only the fields the HL_Admin changed", async () => {
    api.approveReviewItem.mockResolvedValue(
      reviewItem({ review_status: "Approved" }),
    );
    renderDetail();
    fireEvent.change(await screen.findByLabelText(/^Title/), {
      target: { value: "Senior Backend Engineer" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Approve and publish" }),
    );
    await waitFor(() =>
      expect(api.approveReviewItem).toHaveBeenCalledWith("ver-1", {
        title: "Senior Backend Engineer",
      }),
    );
  });

  it("asks for a confirmation when the item has a duplicate flag", async () => {
    api.fetchReviewItem.mockResolvedValue(
      reviewItem({
        duplicate_flags: [
          {
            id: "df-1",
            strength: "strong",
            other_kind: "external_job",
            other_id: "ej-2",
            other_title: "Backend Engineer",
            other_company: "Acme",
            other_status: "Pending_Review",
            signals: ["canonical_url"],
            confirmed: false,
          },
        ],
      }),
    );
    api.approveReviewItem.mockResolvedValue(
      reviewItem({ review_status: "Approved" }),
    );
    renderDetail();
    fireEvent.click(
      await screen.findByRole("button", { name: "Approve and publish" }),
    );
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("This may be a duplicate");
    expect(api.approveReviewItem).not.toHaveBeenCalled();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Approve anyway" }),
    );
    await waitFor(() =>
      expect(api.approveReviewItem).toHaveBeenCalledWith("ver-1", {
        confirm_duplicates: true,
      }),
    );
  });

  it("requires a reason code to reject, with an optional note", async () => {
    api.rejectReviewItem.mockResolvedValue(
      reviewItem({ review_status: "Rejected" }),
    );
    renderDetail();
    fireEvent.click(await screen.findByTestId("reject-open"));
    const dialog = await screen.findByRole("alertdialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    expect(
      await within(dialog).findByText("This field is required."),
    ).toBeInTheDocument();
    expect(api.rejectReviewItem).not.toHaveBeenCalled();
    fireEvent.change(within(dialog).getByLabelText(/Reason/), {
      target: { value: "duplicate" },
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Reject" }));
    await waitFor(() =>
      expect(api.rejectReviewItem).toHaveBeenCalledWith("ver-1", {
        reason_code: "duplicate",
      }),
    );
    expect(await screen.findByTestId("queue")).toHaveTextContent(
      "queue:rejected",
    );
  });

  it("shows the current status and reloads the item on a conflict", async () => {
    api.approveReviewItem.mockRejectedValue(conflict("conflict", "Rejected"));
    renderDetail();
    fireEvent.click(
      await screen.findByRole("button", { name: "Approve and publish" }),
    );
    expect(await screen.findByTestId("decision-error")).toHaveTextContent(
      "Current status: Rejected.",
    );
    // The item is fetched again so the page shows its current state (24.8).
    await waitFor(() =>
      expect(api.fetchReviewItem.mock.calls.length).toBeGreaterThan(1),
    );
  });

  it("shows a decided item's status instead of the decision controls", async () => {
    api.fetchReviewItem.mockResolvedValue(
      reviewItem({ review_status: "Approved", linked_job_id: "job-1" }),
    );
    renderDetail();
    const decision = await screen.findByTestId("decision");
    expect(within(decision).getByRole("status")).toHaveTextContent(
      "This item is no longer waiting: Approved.",
    );
    expect(
      within(decision).getByRole("link", { name: "Open the published job" }),
    ).toHaveAttribute("href", "/admin/jobs/job-1");
    expect(
      screen.queryByRole("button", { name: "Approve and publish" }),
    ).toBeNull();
  });
});
