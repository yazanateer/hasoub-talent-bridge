import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import i18n from "@/i18n";
import * as candidatesApi from "@/lib/candidates/candidatesApi";
import type {
  CandidateRecord,
  LifecycleState,
} from "@/lib/candidates/candidatesApi";
import * as publicJobsApi from "@/lib/jobs/publicJobsApi";
import * as matchingApi from "@/lib/matching/matchingApi";
import type { MatchSelf } from "@/lib/matching/matchingApi";
import { apiError } from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";
import { PendingApprovalJob } from "./PendingApprovalJob";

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

const publicJobs = vi.mocked(publicJobsApi);
const matching = vi.mocked(matchingApi);
const candidates = vi.mocked(candidatesApi);

const JOB = {
  id: "job-1",
  title: "Backend Engineer",
  company_name: "Acme",
  location: "Haifa",
  is_remote: false,
  employment_type: "Full_Time",
  seniority: "Mid",
  description: "Build services.",
  required_skills: ["Python"],
  expiry_date: "2030-01-01",
  referral_available: false,
} as unknown as Awaited<ReturnType<typeof publicJobsApi.fetchPublicJob>>;

const record = (state: LifecycleState) =>
  ({ lifecycle_state: state }) as unknown as CandidateRecord;
const BAND = { band: "Recommended" } as unknown as MatchSelf;

function load({
  rec,
  match = BAND,
  referral = false,
}: {
  rec: CandidateRecord | null;
  match?: MatchSelf | { status: "cv_not_confirmed" };
  referral?: boolean;
}) {
  publicJobs.fetchPublicJob.mockResolvedValue({
    ...JOB,
    referral_available: referral,
  });
  candidates.fetchOwnRecord.mockResolvedValue(rec);
  matching.fetchOwnMatch.mockResolvedValue(match as MatchSelf);
}

function renderJob() {
  return renderWithProviders(<PendingApprovalJob jobId="job-1" />);
}

function expectNoControls() {
  expect(
    screen.queryByRole("button", { name: /apply|request referral/i }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("link", { name: /apply|request referral/i }),
  ).not.toBeInTheDocument();
}

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("PendingApprovalJob", () => {
  it.each([
    ["no record", null, BAND, "register"],
    [
      "CV not confirmed",
      record("Registered"),
      { status: "cv_not_confirmed" as const },
      "cv",
    ],
    ["Registered", record("Registered"), BAND, "scheduling"],
    ["Under_Review", record("Under_Review"), BAND, "scheduling"],
    ["One_on_One_Scheduled", record("One_on_One_Scheduled"), BAND, "wait"],
  ])("shows exactly one next step: %s", async (_n, rec, match, step) => {
    load({ rec, match });
    renderJob();
    expect(await screen.findByTestId(`next-step-${step}`)).toBeInTheDocument();
    expect(screen.getAllByTestId(/^next-step-/)).toHaveLength(1);
    expect(screen.getByTestId("pending-approval")).toHaveTextContent(
      "Applying and requesting a referral open once HasoubLabs approves",
    );
    expectNoControls();
  });

  it("does not promise that booking is open for the scheduling step", async () => {
    load({ rec: record("Registered") });
    renderJob();
    const step = await screen.findByTestId("next-step-scheduling");
    expect(step).toHaveTextContent("after it starts reviewing your profile");
    expect(step.textContent).not.toMatch(/book your/i);
  });

  it("shows three separately labelled items, with nothing about availability in Match", async () => {
    load({ rec: record("Under_Review"), referral: true });
    renderJob();
    const match = await screen.findByTestId("own-band");
    expect(within(match).getByRole("heading")).toHaveTextContent("Your match");
    expect(match).toHaveTextContent("Recommended");
    expect(match).not.toHaveTextContent(/available|opens?\b|request/i);
    expect(within(match).queryByRole("link")).not.toBeInTheDocument();
    expect(
      within(screen.getByTestId("apply-availability")).getByRole("heading"),
    ).toHaveTextContent("Applying");
    expect(
      within(screen.getByTestId("referral-availability")).getByRole("heading"),
    ).toHaveTextContent("Referral request");
    expectNoControls();
  });

  it("omits the referral item when the job has no referral", async () => {
    load({ rec: record("Under_Review") });
    renderJob();
    await screen.findByTestId("apply-availability");
    expect(
      screen.queryByTestId("referral-availability"),
    ).not.toBeInTheDocument();
  });

  it("shows an error with retry and no controls when the status cannot load", async () => {
    load({ rec: record("Under_Review") });
    candidates.fetchOwnRecord.mockRejectedValueOnce(apiError(500, "boom"));
    renderJob();
    const error = await screen.findByTestId("pending-status-error");
    expect(error).not.toHaveTextContent("boom");
    expect(screen.queryByTestId(/^next-step-/)).not.toBeInTheDocument();
    expect(screen.queryByTestId("apply-availability")).not.toBeInTheDocument();
    expectNoControls();
    fireEvent.click(within(error).getByRole("button", { name: "Try again" }));
    await waitFor(() =>
      expect(screen.getByTestId("next-step-scheduling")).toBeInTheDocument(),
    );
    expect(
      screen.queryByTestId("pending-status-error"),
    ).not.toBeInTheDocument();
  });

  it("shows the same error when matching cannot say whether the CV is confirmed", async () => {
    load({ rec: record("Under_Review") });
    matching.fetchOwnMatch.mockRejectedValue(apiError(503, "down"));
    renderJob();
    expect(
      await screen.findByTestId("pending-status-error"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId(/^next-step-/)).not.toBeInTheDocument();
  });

  it("renders right to left in Arabic and Hebrew", async () => {
    for (const [lang, label] of [
      ["ar", "مدى ملاءمتك"],
      ["he", "ההתאמה שלכם"],
    ] as const) {
      await act(() => i18n.changeLanguage(lang));
      load({ rec: record("Under_Review"), referral: true });
      const { unmount } = renderJob();
      expect(await screen.findByText(label)).toBeInTheDocument();
      expect(document.documentElement.dir).toBe("rtl");
      expect(screen.getByTestId("referral-availability")).toBeInTheDocument();
      unmount();
    }
  });
});
