import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import * as candidatesApi from "@/lib/candidates/candidatesApi";
import type { CandidateRecord } from "@/lib/candidates/candidatesApi";
import * as jobsApi from "@/lib/jobs/jobsApi";
import type { JobCandidateRead } from "@/lib/jobs/jobsApi";
import * as referralsApi from "@/lib/referrals/referralsApi";
import { apiError } from "@/test/applicationFixtures";
import { candidateReferral } from "@/test/referralFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

import CandidateJobDetailPage from "./CandidateJobDetailPage";
import CandidateReferralRequestDetailPage from "./CandidateReferralRequestDetailPage";
import CandidateReferralRequestsPage from "./CandidateReferralRequestsPage";

vi.mock("@/lib/jobs/jobsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobs/jobsApi")>()),
  fetchCandidateJob: vi.fn(),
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
  fetchOwnReferralRequests: vi.fn(),
  fetchOwnReferralRequest: vi.fn(),
  fetchOwnReferralHistory: vi.fn(),
}));
const jobs = vi.mocked(jobsApi);
const candidates = vi.mocked(candidatesApi);
const applications = vi.mocked(applicationsApi);
const referrals = vi.mocked(referralsApi);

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

function renderJob() {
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

afterEach(() => vi.resetAllMocks());

describe("Request referral control (12.1-12.5)", () => {
  it("shows the control only for an Approved_Active Candidate on a referral job with no request", async () => {
    jobs.fetchCandidateJob.mockResolvedValue(job(true));
    applications.fetchOwnApplicationForJob.mockResolvedValue(null);
    candidates.fetchOwnRecord.mockResolvedValue(record("Approved_Active"));
    referrals.fetchOwnReferralRequestForJob.mockResolvedValue(null);
    renderJob();
    expect(
      await screen.findByRole("button", { name: "Request referral" }),
    ).toBeEnabled();
  });

  it.each([
    ["not a referral job", false, "Approved_Active"],
    ["not Approved_Active", true, "Placed"],
  ])("hides the control when the job is %s", async (_, referral, state) => {
    jobs.fetchCandidateJob.mockResolvedValue(job(referral));
    applications.fetchOwnApplicationForJob.mockResolvedValue(null);
    candidates.fetchOwnRecord.mockResolvedValue(record(state));
    referrals.fetchOwnReferralRequestForJob.mockResolvedValue(null);
    renderJob();
    await screen.findByRole("button", { name: "Apply" });
    if (referral) await screen.findByTestId("referral-section");
    await waitFor(() =>
      expect(
        screen.queryByRole("button", { name: "Request referral" }),
      ).not.toBeInTheDocument(),
    );
    if (!referral) {
      expect(referrals.fetchOwnReferralRequestForJob).not.toHaveBeenCalled();
    }
  });

  it("hides the control when the job is not open (the job request fails)", async () => {
    jobs.fetchCandidateJob.mockRejectedValue(apiError(409, "job_not_open"));
    renderJob();
    await screen.findByRole("alert");
    expect(
      screen.queryByRole("button", { name: "Request referral" }),
    ).not.toBeInTheDocument();
  });

  it('shows the status label, "With HL" for Requested, when a request exists', async () => {
    jobs.fetchCandidateJob.mockResolvedValue(job(true));
    applications.fetchOwnApplicationForJob.mockResolvedValue(null);
    candidates.fetchOwnRecord.mockResolvedValue(record("Approved_Active"));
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
  });

  it("submits nothing before confirm, nothing on cancel, then the job and consent on confirm", async () => {
    jobs.fetchCandidateJob.mockResolvedValue(job(true));
    applications.fetchOwnApplicationForJob.mockResolvedValue(null);
    candidates.fetchOwnRecord.mockResolvedValue(record("Approved_Active"));
    referrals.fetchOwnReferralRequestForJob.mockResolvedValue(null);
    referrals.createReferralRequest.mockResolvedValue(candidateReferral());
    renderJob();

    const trigger = await screen.findByRole("button", {
      name: "Request referral",
    });
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent(/reviews your request first/);
    expect(dialog).toHaveTextContent(/full name/);
    expect(dialog).toHaveTextContent(/company's site/);
    expect(referrals.createReferralRequest).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() =>
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument(),
    );
    expect(referrals.createReferralRequest).not.toHaveBeenCalled();
    expect(trigger).toBeEnabled();

    fireEvent.click(trigger);
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Send request",
      }),
    );
    await waitFor(() =>
      expect(referrals.createReferralRequest).toHaveBeenCalledWith("job-1"),
    );
  });

  it("disables the control while the request is in flight", async () => {
    jobs.fetchCandidateJob.mockResolvedValue(job(true));
    applications.fetchOwnApplicationForJob.mockResolvedValue(null);
    candidates.fetchOwnRecord.mockResolvedValue(record("Approved_Active"));
    referrals.fetchOwnReferralRequestForJob.mockResolvedValue(null);
    referrals.createReferralRequest.mockReturnValue(new Promise(() => {}));
    renderJob();
    fireEvent.click(
      await screen.findByRole("button", { name: "Request referral" }),
    );
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Send request",
      }),
    );
    expect(
      await screen.findByRole("button", { name: "Requesting..." }),
    ).toBeDisabled();
  });

  it("shows the kind of rejection and reloads the request", async () => {
    jobs.fetchCandidateJob.mockResolvedValue(job(true));
    applications.fetchOwnApplicationForJob.mockResolvedValue(null);
    candidates.fetchOwnRecord.mockResolvedValue(record("Approved_Active"));
    referrals.fetchOwnReferralRequestForJob.mockResolvedValue(null);
    referrals.createReferralRequest.mockRejectedValue(
      apiError(409, "job_not_open"),
    );
    renderJob();
    fireEvent.click(
      await screen.findByRole("button", { name: "Request referral" }),
    );
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Send request",
      }),
    );
    expect(
      await screen.findByText("This job is not open any more."),
    ).toHaveAttribute("role", "alert");
    await waitFor(() =>
      expect(referrals.fetchOwnReferralRequestForJob).toHaveBeenCalledTimes(2),
    );
  });
});

describe("CandidateReferralRequestsPage (12.6, 12.12, 12.14)", () => {
  it("shows a loading state, then the list in server order with status labels", async () => {
    referrals.fetchOwnReferralRequests.mockResolvedValue({
      items: [
        candidateReferral("Referred", {
          id: "ref-2",
          job_title: "مهندس بيانات",
        }),
        candidateReferral("Requested"),
      ],
      next_cursor: null,
      total_count: 2,
    });
    renderWithProviders(<CandidateReferralRequestsPage />);
    expect(screen.getByRole("status")).toBeInTheDocument();
    const cards = await screen.findAllByTestId("referral-card");
    expect(cards).toHaveLength(2);
    expect(within(cards[0]!).getByText("مهندس بيانات")).toHaveAttribute(
      "dir",
      "auto",
    );
    expect(within(cards[0]!).getByTestId("referral-status")).toHaveTextContent(
      "Referred",
    );
    expect(within(cards[1]!).getByTestId("referral-status")).toHaveTextContent(
      "With HL",
    );
    expect(within(cards[1]!).getByText("Acme")).toBeInTheDocument();
  });

  it("shows the empty state", async () => {
    referrals.fetchOwnReferralRequests.mockResolvedValue({
      items: [],
      next_cursor: null,
      total_count: 0,
    });
    renderWithProviders(<CandidateReferralRequestsPage />);
    expect(
      await screen.findByText("You have not requested any referrals yet."),
    ).toBeInTheDocument();
  });

  it("shows the error state with a working retry", async () => {
    referrals.fetchOwnReferralRequests
      .mockRejectedValueOnce(apiError(503, "dependency_unavailable"))
      .mockResolvedValue({ items: [], next_cursor: null, total_count: 0 });
    renderWithProviders(<CandidateReferralRequestsPage />);
    const alert = await screen.findByRole("alert");
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(
      await screen.findByText("You have not requested any referrals yet."),
    ).toBeInTheDocument();
  });

  it("shows the details-unavailable placeholder", async () => {
    referrals.fetchOwnReferralRequests.mockResolvedValue({
      items: [
        candidateReferral("Requested", {
          job_title: null,
          job_company_name: null,
          job_details_available: false,
        }),
      ],
      next_cursor: null,
      total_count: 1,
    });
    renderWithProviders(<CandidateReferralRequestsPage />);
    expect(await screen.findByTestId("details-unavailable")).toHaveTextContent(
      "Details unavailable",
    );
    expect(screen.getByTestId("referral-status")).toBeInTheDocument();
  });
});

describe("CandidateReferralRequestDetailPage (12.6, 12.10, 12.11)", () => {
  it("shows the history oldest first and only a link to HL threads", async () => {
    referrals.fetchOwnReferralRequest.mockResolvedValue(
      candidateReferral("Referred"),
    );
    referrals.fetchOwnReferralHistory.mockResolvedValue([
      {
        to_status: "Requested",
        actor_kind: "Candidate",
        created_at: "2026-11-18T09:00:00+00:00",
      },
      {
        to_status: "Sent_To_Referrer",
        actor_kind: "HL_Admin",
        created_at: "2026-11-19T09:00:00+00:00",
      },
      {
        to_status: "Referred",
        actor_kind: "Referrer",
        created_at: "2026-11-20T09:00:00+00:00",
      },
    ]);
    renderWithProviders(
      <Routes>
        <Route
          path="/candidate/referral-requests/:requestId"
          element={<CandidateReferralRequestDetailPage />}
        />
      </Routes>,
      "/candidate/referral-requests/ref-1",
    );
    const rows = await screen.findAllByTestId("referral-history-entry");
    expect(rows.map((row) => row.textContent)).toEqual([
      expect.stringContaining("With HL"),
      expect.stringContaining("Sent to referrer"),
      expect.stringContaining("Referred"),
    ]);
    expect(within(rows[2]!).getByText("Referrer")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Message HL" })).toHaveAttribute(
      "href",
      "/candidate/threads",
    );
    expect(screen.queryByText(/contact the referrer/i)).not.toBeInTheDocument();
  });
});
