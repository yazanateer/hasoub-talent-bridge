import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import { peekIntent, rememberReturnTarget } from "@/lib/auth/returnIntent";
import * as candidatesApi from "@/lib/candidates/candidatesApi";
import type { CandidateRecord } from "@/lib/candidates/candidatesApi";
import * as jobsApi from "@/lib/jobs/jobsApi";
import type { JobCandidateRead } from "@/lib/jobs/jobsApi";
import * as publicJobsApi from "@/lib/jobs/publicJobsApi";
import * as matchingApi from "@/lib/matching/matchingApi";
import * as referralsApi from "@/lib/referrals/referralsApi";
import { apiError } from "@/test/applicationFixtures";
import { candidateReferral } from "@/test/referralFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

import CandidateJobDetailPage from "./CandidateJobDetailPage";

vi.mock("@/lib/jobs/jobsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobs/jobsApi")>()),
  fetchCandidateJob: vi.fn(),
}));
vi.mock("@/lib/jobs/publicJobsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobs/publicJobsApi")>()),
  fetchPublicJob: vi.fn(),
}));
vi.mock("@/lib/matching/matchingApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/matching/matchingApi")>()),
  fetchOwnMatch: vi.fn(),
}));
vi.mock("@/lib/candidates/candidatesApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/candidates/candidatesApi")>()),
  fetchOwnRecord: vi.fn(),
}));
vi.mock("@/lib/applications/applicationsApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/applications/applicationsApi")
  >()),
  fetchOwnApplicationForJob: vi.fn(),
}));
vi.mock("@/lib/referrals/referralsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/referrals/referralsApi")>()),
  fetchOwnReferralRequestForJob: vi.fn(),
  createReferralRequest: vi.fn(),
}));
const jobs = vi.mocked(jobsApi);
const publicJobs = vi.mocked(publicJobsApi);
const matching = vi.mocked(matchingApi);
const candidates = vi.mocked(candidatesApi);
const applications = vi.mocked(applicationsApi);
const referrals = vi.mocked(referralsApi);

const PATH = "/candidate/jobs/job-1";

function job(referral: boolean): JobCandidateRead {
  return {
    id: "job-1",
    title: "Backend Engineer",
    company_name: "Acme",
    location: "Haifa",
    is_remote: false,
    employment_type: "Full_Time",
    seniority: "Mid",
    description: "Build things.",
    required_skills: [],
    nice_to_have_skills: [],
    salary: null,
    application_link: "https://acme.example/jobs/1",
    source: referral ? "Referral" : "HL_Posted",
    expiry_date: "2026-12-31",
    referral_available: referral,
  } as JobCandidateRead;
}

function record(state: string): CandidateRecord {
  return { lifecycle_state: state } as unknown as CandidateRecord;
}

function approvedReferralJob() {
  jobs.fetchCandidateJob.mockResolvedValue(job(true));
  applications.fetchOwnApplicationForJob.mockResolvedValue(null);
  candidates.fetchOwnRecord.mockResolvedValue(record("Approved_Active"));
  referrals.fetchOwnReferralRequestForJob.mockResolvedValue(null);
}

function renderJob() {
  return renderWithProviders(
    <Routes>
      <Route
        path="/candidate/jobs/:jobId"
        element={<CandidateJobDetailPage />}
      />
    </Routes>,
    PATH,
  );
}

beforeEach(() => {
  window.sessionStorage.clear();
  rememberReturnTarget(PATH, "request_referral");
});
afterEach(() => vi.resetAllMocks());

describe("CandidateJobDetailPage with the request_referral Intent (8.x)", () => {
  it("focuses the trigger, clears the Intent and creates nothing until confirm", async () => {
    approvedReferralJob();
    referrals.fetchOwnReferralRequestForJob
      .mockResolvedValueOnce(null)
      .mockResolvedValue(candidateReferral("Requested"));
    referrals.createReferralRequest.mockResolvedValue(
      candidateReferral("Requested"),
    );
    renderJob();
    const trigger = await screen.findByRole("button", {
      name: "Request referral",
    });
    await waitFor(() => expect(trigger).toHaveFocus());
    expect(peekIntent(PATH)).toBeNull();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(referrals.createReferralRequest).not.toHaveBeenCalled();

    fireEvent.click(trigger);
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Send request",
      }),
    );
    await waitFor(() =>
      expect(referrals.createReferralRequest).toHaveBeenCalledTimes(1),
    );
    expect(await screen.findByTestId("referral-status")).toHaveTextContent(
      "With HL",
    );
    expect(
      screen.queryByRole("button", { name: "Request referral" }),
    ).not.toBeInTheDocument();
  });

  it("shows the existing request's status on a second visit, with no control", async () => {
    approvedReferralJob();
    referrals.fetchOwnReferralRequestForJob.mockResolvedValue(
      candidateReferral("Requested"),
    );
    renderJob();
    expect(await screen.findByTestId("referral-status")).toHaveTextContent(
      "With HL",
    );
    expect(
      screen.queryByRole("button", { name: "Request referral" }),
    ).not.toBeInTheDocument();
    expect(referrals.createReferralRequest).not.toHaveBeenCalled();
    await waitFor(() => expect(peekIntent(PATH)).toBeNull());
  });

  it("says the job is closed and shows no control", async () => {
    jobs.fetchCandidateJob.mockRejectedValue(apiError(409, "job_not_open"));
    renderJob();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This job is closed, so a referral cannot be requested.",
    );
    expect(
      screen.queryByRole("button", { name: "Request referral" }),
    ).not.toBeInTheDocument();
    await waitFor(() => expect(peekIntent(PATH)).toBeNull());
  });

  it("says the job offers no referrals and shows no control", async () => {
    jobs.fetchCandidateJob.mockResolvedValue(job(false));
    applications.fetchOwnApplicationForJob.mockResolvedValue(null);
    renderJob();
    expect(await screen.findByTestId("referral-not-offered")).toHaveTextContent(
      "does not offer referrals",
    );
    expect(
      screen.queryByRole("button", { name: "Request referral" }),
    ).not.toBeInTheDocument();
    expect(referrals.createReferralRequest).not.toHaveBeenCalled();
    await waitFor(() => expect(peekIntent(PATH)).toBeNull());
  });

  it("keeps the page and creates nothing when confirm fails", async () => {
    approvedReferralJob();
    referrals.createReferralRequest.mockRejectedValue(
      apiError(503, "dependency_unavailable"),
    );
    renderJob();
    const trigger = await screen.findByRole("button", {
      name: "Request referral",
    });
    fireEvent.click(trigger);
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Send request",
      }),
    );
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Backend Engineer" }),
    ).toBeInTheDocument();
    expect(
      await screen.findByRole("button", { name: "Request referral" }),
    ).toBeEnabled();
    expect(screen.queryByTestId("referral-status")).not.toBeInTheDocument();
  });

  it("offers retry when the job fails to load, then focuses the trigger", async () => {
    approvedReferralJob();
    jobs.fetchCandidateJob
      .mockRejectedValueOnce(apiError(503, "dependency_unavailable"))
      .mockResolvedValue(job(true));
    renderJob();
    const alert = await screen.findByRole("alert");
    expect(peekIntent(PATH)).toBe("request_referral");
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    const trigger = await screen.findByRole("button", {
      name: "Request referral",
    });
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("shows the pending-approval explanation and no control to an Unapproved_Candidate", async () => {
    jobs.fetchCandidateJob.mockRejectedValue(
      apiError(403, "browsing_not_available"),
    );
    publicJobs.fetchPublicJob.mockResolvedValue({
      ...job(true),
      referral_available: true,
    } as unknown as Awaited<ReturnType<typeof publicJobsApi.fetchPublicJob>>);
    candidates.fetchOwnRecord.mockResolvedValue(record("Under_Review"));
    matching.fetchOwnMatch.mockResolvedValue({
      status: "cv_not_confirmed",
    } as unknown as Awaited<ReturnType<typeof matchingApi.fetchOwnMatch>>);
    renderJob();
    expect(
      await screen.findByText(/requesting a referral open once/i),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /apply|request referral/i }),
    ).not.toBeInTheDocument();
    expect(referrals.createReferralRequest).not.toHaveBeenCalled();
    await waitFor(() => expect(peekIntent(PATH)).toBeNull());
  });
});
