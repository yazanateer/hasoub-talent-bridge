import { fireEvent, screen, waitFor } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import * as jobsApi from "@/lib/jobs/jobsApi";
import type { JobCandidateRead } from "@/lib/jobs/jobsApi";
import {
  JOB,
  apiError,
  candidateApplication,
} from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

import CandidateJobDetailPage from "./CandidateJobDetailPage";

vi.mock("@/lib/jobs/jobsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobs/jobsApi")>()),
  fetchCandidateJob: vi.fn(),
}));
vi.mock("@/lib/applications/applicationsApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/applications/applicationsApi")
  >()),
  fetchOwnApplicationForJob: vi.fn(),
  applyToJob: vi.fn(),
  reportOwnStatus: vi.fn(),
}));
const jobs = vi.mocked(jobsApi);
const applications = vi.mocked(applicationsApi);

const OPEN_JOB = {
  id: "job-1",
  title: "Backend Engineer",
  company_name: "Acme",
  location: "Haifa",
  is_remote: false,
  employment_type: "Full_Time",
  seniority: "Mid",
  description: "Build and run our Python services.",
  required_skills: ["Python"],
  nice_to_have_skills: [],
  salary: null,
  application_link: JOB.application_link,
  expiry_date: "2026-12-31",
  referral_available: false,
} as unknown as JobCandidateRead;

function renderPage() {
  return renderWithProviders(
    <Routes>
      <Route
        path="/candidate/jobs/:jobId"
        element={<CandidateJobDetailPage />}
      />
    </Routes>,
    "/candidate/jobs/job-1",
  );
}

afterEach(() => {
  vi.resetAllMocks();
  vi.restoreAllMocks();
});

describe("CandidateJobDetailPage", () => {
  it("shows Apply when the candidate has no application for the job", async () => {
    jobs.fetchCandidateJob.mockResolvedValue(OPEN_JOB);
    applications.fetchOwnApplicationForJob.mockResolvedValue(null);
    renderPage();

    expect(await screen.findByRole("button", { name: "Apply" })).toBeEnabled();
    expect(applications.fetchOwnApplicationForJob).toHaveBeenCalledWith(
      "job-1",
    );
    expect(screen.queryByTestId("application-status")).not.toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "My applications" }),
    ).toHaveAttribute("href", "/candidate/applications");
    // The plain-text link row stays, left to right.
    expect(screen.getByText(JOB.application_link)).toHaveAttribute(
      "dir",
      "ltr",
    );
  });

  it("applies, opens the link in a new tab and then shows the status", async () => {
    jobs.fetchCandidateJob.mockResolvedValue(OPEN_JOB);
    applications.fetchOwnApplicationForJob.mockResolvedValue(null);
    applications.applyToJob.mockResolvedValue({
      application: candidateApplication("Interested"),
      application_link: JOB.application_link,
      job_is_open: true,
      created: true,
    });
    const tab = {
      opener: window as unknown,
      location: { href: "about:blank" },
      close: vi.fn(),
    };
    vi.spyOn(window, "open").mockImplementation(() => tab as unknown as Window);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Apply" }));

    await waitFor(() => expect(tab.location.href).toBe(JOB.application_link));
    expect(tab.opener).toBeNull();
    expect(await screen.findByTestId("application-status")).toHaveTextContent(
      "Interested",
    );
    expect(
      screen.getByRole("button", { name: "I submitted my application" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Apply" }),
    ).not.toBeInTheDocument();
    // Still on the platform's job page.
    expect(
      screen.getByRole("heading", { name: "Backend Engineer" }),
    ).toBeInTheDocument();
  });

  it("shows the status and stage actions instead of Apply for an existing application", async () => {
    jobs.fetchCandidateJob.mockResolvedValue(OPEN_JOB);
    applications.fetchOwnApplicationForJob.mockResolvedValue(
      candidateApplication("Submitted"),
    );
    renderPage();

    expect(await screen.findByTestId("application-status")).toHaveTextContent(
      "Submitted",
    );
    expect(
      screen.getByRole("button", { name: "I have an interview" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Apply" }),
    ).not.toBeInTheDocument();
  });

  it.each([
    [403, "browsing_not_available"],
    [404, "not_found"],
    [503, "dependency_unavailable"],
  ])(
    "shows no Apply control when the job request fails (%i %s)",
    async (status, code) => {
      jobs.fetchCandidateJob.mockRejectedValue(apiError(status, code));
      renderPage();

      expect(await screen.findByRole("alert")).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "Apply" }),
      ).not.toBeInTheDocument();
      // Not even asked: no job, no application lookup.
      expect(applications.fetchOwnApplicationForJob).not.toHaveBeenCalled();
    },
  );

  it("shows no Apply control when the application lookup fails", async () => {
    jobs.fetchCandidateJob.mockResolvedValue(OPEN_JOB);
    applications.fetchOwnApplicationForJob.mockRejectedValue(
      apiError(503, "dependency_unavailable"),
    );
    renderPage();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A service is temporarily unavailable. Try again shortly.",
    );
    expect(
      screen.queryByRole("button", { name: "Apply" }),
    ).not.toBeInTheDocument();
  });

  it("shows no score or band", async () => {
    jobs.fetchCandidateJob.mockResolvedValue(OPEN_JOB);
    applications.fetchOwnApplicationForJob.mockResolvedValue(
      candidateApplication("Interested"),
    );
    const { container } = renderPage();
    await screen.findByTestId("application-status");
    expect(container.textContent).not.toMatch(/score|recommended|stretch/i);
  });
});
