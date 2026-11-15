import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import {
  JOB,
  apiError,
  candidateApplication,
} from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

import CandidateApplicationsPage from "./CandidateApplicationsPage";

vi.mock("@/lib/applications/applicationsApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/applications/applicationsApi")
  >()),
  fetchOwnApplications: vi.fn(),
  reportOwnStatus: vi.fn(),
}));
const api = vi.mocked(applicationsApi);

afterEach(() => vi.resetAllMocks());

describe("CandidateApplicationsPage", () => {
  it("lists status, job title, company and last change", async () => {
    api.fetchOwnApplications.mockResolvedValue({
      items: [
        candidateApplication("Submitted"),
        candidateApplication("Hired", {
          id: "app-2",
          job_id: "job-2",
          job: { ...JOB, title: "مهندس بيانات", company_name: "Globex" },
        }),
      ],
      next_cursor: null,
    });
    renderWithProviders(<CandidateApplicationsPage />);

    const cards = await screen.findAllByTestId("application-card");
    expect(cards).toHaveLength(2);
    const first = within(cards[0]!);
    expect(
      first.getByRole("heading", { name: "Backend Engineer" }),
    ).toBeInTheDocument();
    expect(first.getByText("Acme")).toBeInTheDocument();
    expect(first.getByTestId("application-status")).toHaveTextContent(
      "Submitted",
    );
    expect(first.getByText(/Last update/)).toHaveTextContent(/2026/);
    expect(
      first.getByRole("button", { name: "I have an interview" }),
    ).toBeInTheDocument();
    expect(first.getByRole("link", { name: "View job" })).toHaveAttribute(
      "href",
      "/candidate/jobs/job-1",
    );

    const second = within(cards[1]!);
    // Bidirectional text: user-entered titles carry dir="auto".
    expect(second.getByText("مهندس بيانات")).toHaveAttribute("dir", "auto");
    expect(second.getByText("Globex")).toHaveAttribute("dir", "auto");
    expect(second.getByTestId("application-status")).toHaveTextContent("Hired");
    expect(second.queryByRole("button")).not.toBeInTheDocument();
  });

  it("shows a Stale application with a visible reactivation action", async () => {
    api.fetchOwnApplications.mockResolvedValue({
      items: [candidateApplication("Stale")],
      next_cursor: null,
    });
    api.reportOwnStatus.mockResolvedValue(candidateApplication("Submitted"));
    renderWithProviders(<CandidateApplicationsPage />);

    expect(await screen.findByTestId("application-status")).toHaveTextContent(
      "Stale",
    );
    const group = screen.getByRole("group", {
      name: "Update this application",
    });
    expect(group).toBeVisible();

    fireEvent.click(
      within(group).getByRole("button", { name: "I submitted my application" }),
    );
    await waitFor(() =>
      expect(api.reportOwnStatus).toHaveBeenCalledWith("app-1", "Submitted"),
    );
  });

  it("shows the empty state", async () => {
    api.fetchOwnApplications.mockResolvedValue({
      items: [],
      next_cursor: null,
    });
    renderWithProviders(<CandidateApplicationsPage />);
    expect(
      await screen.findByText(
        "You have no applications yet. Open a job and choose Apply.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Browse open jobs" }),
    ).toHaveAttribute("href", "/candidate/jobs");
  });

  it("degrades gracefully when job details are unavailable", async () => {
    api.fetchOwnApplications.mockResolvedValue({
      items: [
        candidateApplication("Submitted", {
          job: null,
          job_details_available: false,
        }),
      ],
      next_cursor: null,
    });
    renderWithProviders(<CandidateApplicationsPage />);

    expect(
      await screen.findByText("Job details are temporarily unavailable."),
    ).toBeInTheDocument();
    // The status and the actions still work without the job.
    expect(screen.getByTestId("application-status")).toHaveTextContent(
      "Submitted",
    );
    expect(
      screen.getByRole("button", { name: "I have an interview" }),
    ).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "View job" })).toBeNull();
  });

  it("offers no link to a job that is no longer open", async () => {
    api.fetchOwnApplications.mockResolvedValue({
      items: [
        candidateApplication("Interested", {
          job: { ...JOB, is_open: false },
        }),
      ],
      next_cursor: null,
    });
    renderWithProviders(<CandidateApplicationsPage />);
    await screen.findByTestId("application-card");
    expect(screen.queryByRole("link", { name: "View job" })).toBeNull();
    expect(
      screen.queryByRole("link", { name: "Open the application page" }),
    ).toBeNull();
    // Self-reporting does not depend on the job being open.
    expect(
      screen.getByRole("button", { name: "I submitted my application" }),
    ).toBeInTheDocument();
  });

  it("loads the next page", async () => {
    api.fetchOwnApplications
      .mockResolvedValueOnce({
        items: [candidateApplication("Submitted")],
        next_cursor: "c1",
      })
      .mockResolvedValueOnce({
        items: [candidateApplication("Offer", { id: "app-2" })],
        next_cursor: null,
      });
    renderWithProviders(<CandidateApplicationsPage />);

    fireEvent.click(await screen.findByRole("button", { name: "Load more" }));

    await waitFor(() =>
      expect(screen.getAllByTestId("application-card")).toHaveLength(2),
    );
    expect(api.fetchOwnApplications).toHaveBeenLastCalledWith("c1");
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
  });

  it("shows a localized error", async () => {
    api.fetchOwnApplications.mockRejectedValue(
      apiError(503, "dependency_unavailable"),
    );
    renderWithProviders(<CandidateApplicationsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A service is temporarily unavailable. Try again shortly.",
    );
  });
});
