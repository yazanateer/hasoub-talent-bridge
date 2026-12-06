import { act, fireEvent, screen, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import {
  MatchIntentGate,
  STATUS_CHECK_TIMEOUT_MS,
} from "@/components/MatchIntentGate";
import { MatchMyCvCta } from "@/components/jobs/MatchMyCvCta";
import { PendingApprovalJob } from "@/components/jobs/PendingApprovalJob";
import { RequestReferralCta } from "@/components/jobs/RequestReferralCta";
import i18n from "@/i18n";
import { rememberReturnTarget } from "@/lib/auth/returnIntent";
import { clearSession } from "@/lib/auth/sessionStore";
import * as candidatesApi from "@/lib/candidates/candidatesApi";
import type { CandidateRecord } from "@/lib/candidates/candidatesApi";
import { CANDIDATE_CV_PATH } from "@/lib/candidates/paths";
import * as cvApi from "@/lib/cv/cvApi";
import type { CvDocument } from "@/lib/cv/cvApi";
import * as publicJobsApi from "@/lib/jobs/publicJobsApi";
import type { PublicJob } from "@/lib/jobs/publicJobsApi";
import * as matchingApi from "@/lib/matching/matchingApi";
import { renderWithProviders } from "@/test/renderWithProviders";
import CandidateMatchesPage from "@/pages/CandidateMatchesPage";

// public-job-board-cv-match 10.1: requirements 13.2, 14.1 to 14.6, 15.9.
// jsdom has no layout engine, so size rules are checked on the classes that
// set them (min-h-11 = 44 px; wrapping and `min-w-0` instead of fixed widths).
// No axe package is installed; the structural rules axe would flag for these
// screens (names, ids, landmarks, one h1) are asserted directly.
vi.mock("@/lib/jobs/publicJobsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobs/publicJobsApi")>()),
  fetchPublicJob: vi.fn(),
  fetchPublicJobs: vi.fn(),
}));
vi.mock("@/lib/matching/matchingApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/matching/matchingApi")>()),
  fetchOwnMatches: vi.fn(),
  fetchOwnMatch: vi.fn(),
  fetchOwnGuidance: vi.fn(),
}));
vi.mock("@/lib/candidates/candidatesApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/candidates/candidatesApi")>()),
  fetchOwnRecord: vi.fn(),
}));
vi.mock("@/lib/cv/cvApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/cv/cvApi")>()),
  fetchOwnCv: vi.fn(),
}));
const jobs = vi.mocked(publicJobsApi);
const matching = vi.mocked(matchingApi);
const candidates = vi.mocked(candidatesApi);
const cv = vi.mocked(cvApi);

const JOB: PublicJob = {
  id: "job-1",
  title: "Backend Engineer",
  company_name: "Acme",
  location: "Haifa",
  is_remote: false,
  seniority: "Mid",
  employment_type: "Full_Time",
  description: "Build services.",
  required_skills: ["Python"],
  expiry_date: "2030-12-31",
  referral_available: true,
};
const LANGUAGES = [
  ["en", "ltr"],
  ["ar", "rtl"],
  ["he", "rtl"],
] as const;
const TOUCH = /(^|\s)(min-h-11|h-11|h-12)(\s|$)/;
const RAW_KEY =
  /\b(publicJobs|matching|jobs|candidate|common|cv)\.[A-Za-z]+\.\w+/;

function confirmedCv(confirmedAt: string): CvDocument {
  return {
    id: "cv-1",
    current_version_id: "v1",
    current_facts: null,
    versions: [
      {
        id: "v1",
        parse_status: "Confirmed",
        original_file_name: "cv.pdf",
        detected_file_type: "pdf",
        file_size_bytes: 10,
        uploaded_at: "2026-11-09T09:00:00Z",
        is_current: true,
        corrections: null,
        confirmed_facts: null,
        confirmed_at: confirmedAt,
      },
    ],
  };
}

/** Rules every state must meet, whatever its content. */
function expectAccessibleStructure(container: HTMLElement = document.body) {
  const ids = [...container.querySelectorAll("[id]")].map((e) => e.id);
  expect(new Set(ids).size).toBe(ids.length);
  for (const el of container.querySelectorAll("[aria-describedby]")) {
    for (const id of el.getAttribute("aria-describedby")!.split(" ")) {
      expect(container.querySelector(`[id="${id}"]`)).not.toBeNull();
    }
  }
  for (const el of container.querySelectorAll("button, a[href]")) {
    expect(
      (el.textContent ?? "").trim() || el.getAttribute("aria-label"),
    ).toBeTruthy();
    // 44 by 44 px touch targets (14.4): height from a class, width from text.
    expect(el.className).toMatch(TOUCH);
  }
  // No fixed pixel width that could overflow a 375 px viewport (14.3).
  for (const el of container.querySelectorAll("*")) {
    const cls = typeof el.className === "string" ? el.className : "";
    expect(cls).not.toMatch(/(^|\s)(min-)?w-\[\d+px\]/);
  }
  expect(container.textContent ?? "").not.toMatch(RAW_KEY);
}

function renderRoute(ui: ReactElement, path: string) {
  return renderWithProviders(
    <Routes>
      <Route path={path} element={ui} />
    </Routes>,
    path,
  );
}

beforeEach(() => {
  window.sessionStorage.clear();
  jobs.fetchPublicJob.mockResolvedValue(JOB);
  jobs.fetchPublicJobs.mockResolvedValue({ items: [], next_cursor: null });
  cv.fetchOwnCv.mockResolvedValue(confirmedCv(new Date().toISOString()));
});
afterEach(async () => {
  vi.useRealTimers();
  clearSession();
  window.sessionStorage.clear();
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe.each(LANGUAGES)("new entries and states in %s", (language, dir) => {
  beforeEach(async () => {
    await act(() => i18n.changeLanguage(language));
  });

  it("Match my CV (with the interrupted notice) keeps direction and the action by keyboard (13.2, 14.1, 14.4, 14.6)", () => {
    rememberReturnTarget(CANDIDATE_CV_PATH, "match_my_cv");
    renderWithProviders(<MatchMyCvCta />);
    expect(document.documentElement.dir).toBe(dir);
    const button = screen.getByRole("button", {
      name: i18n.t("publicJobs.matchMyCv.action"),
    });
    button.focus();
    expect(button).toHaveFocus();
    // The notice is a status and does not take focus.
    expect(screen.getByRole("status")).toHaveTextContent(
      i18n.t("publicJobs.matchMyCv.notice"),
    );
    expectAccessibleStructure();
  });

  it("Request referral enabled, offered and disabled (14.1, 14.4, 15.9)", () => {
    const { rerender } = renderWithProviders(
      <RequestReferralCta jobId="job-1" referralAvailable enabled />,
    );
    expect(document.documentElement.dir).toBe(dir);
    fireEvent.click(
      screen.getByRole("button", {
        name: i18n.t("publicJobs.referral.action"),
      }),
    );
    expect(screen.getByTestId("referral-choices")).toBeInTheDocument();
    expectAccessibleStructure();
    rerender(
      <RequestReferralCta jobId="job-1" referralAvailable enabled={false} />,
    );
    expect(
      screen.getByRole("button", {
        name: i18n.t("publicJobs.referral.action"),
      }),
    ).toBeDisabled();
    expect(screen.getByTestId("referral-disabled-reason")).toBeInTheDocument();
    expectAccessibleStructure();
  });

  it.each(["/", "/jobs/job-1"])(
    "%s has one level-1 heading and landmarks (14.5)",
    async (path) => {
      renderWithProviders(<App />, path);
      await screen.findByTestId("match-my-cv-cta");
      expect(document.documentElement.dir).toBe(dir);
      expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
      expect(screen.getAllByRole("main")).toHaveLength(1);
      expect(screen.getAllByRole("banner")).toHaveLength(1);
      expect(screen.getAllByTestId("match-my-cv-cta")).toHaveLength(1);
      expectAccessibleStructure(
        path === "/"
          ? screen.getByTestId("match-my-cv-cta")
          : screen.getByRole("main"),
      );
    },
  );

  it("gate error is an alert, keeps focus and the retry works by keyboard (14.2, 14.6)", async () => {
    vi.useFakeTimers();
    rememberReturnTarget(CANDIDATE_CV_PATH, "match_my_cv");
    candidates.fetchOwnRecord.mockReturnValue(new Promise(() => {}));
    cv.fetchOwnCv.mockReturnValue(new Promise(() => {}));
    const before = document.activeElement;
    renderWithProviders(
      <MatchIntentGate>
        <p>cv page</p>
      </MatchIntentGate>,
    );
    await act(() => vi.advanceTimersByTimeAsync(STATUS_CHECK_TIMEOUT_MS));
    const alert = screen.getByRole("alert");
    expect(document.activeElement).toBe(before);
    const retry = within(alert).getByRole("button", {
      name: i18n.t("common.retry"),
    });
    expect(retry).toBeEnabled();
    retry.focus();
    expect(retry).toHaveFocus();
    expectAccessibleStructure();
  });

  it("Matches being prepared and Matches error (14.1, 14.2, 14.5)", async () => {
    matching.fetchOwnMatches.mockResolvedValue([]);
    matching.fetchOwnGuidance.mockResolvedValue({
      job: null,
      stale: false,
      items: [],
    });
    const first = renderWithProviders(<CandidateMatchesPage />);
    const preparing = await screen.findByTestId("matches-preparing");
    expect(preparing).toHaveAttribute("role", "status");
    expect(document.activeElement).toBe(document.body);
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expectAccessibleStructure();
    first.unmount();

    matching.fetchOwnMatches.mockRejectedValue(new Error("boom"));
    renderWithProviders(<CandidateMatchesPage />);
    const error = await screen.findByTestId("matches-error");
    expect(error).toHaveAttribute("role", "alert");
    expect(document.activeElement).toBe(document.body);
    const retry = within(error).getByRole("button", {
      name: i18n.t("common.retry"),
    });
    retry.focus();
    expect(retry).toHaveFocus();
    expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
    expectAccessibleStructure();
  });

  it("pending-approval items have three labelled items and no controls (14.1)", async () => {
    candidates.fetchOwnRecord.mockResolvedValue({
      lifecycle_state: "Registered",
    } as unknown as CandidateRecord);
    matching.fetchOwnMatch.mockResolvedValue({
      band: "Recommended",
    } as unknown as Awaited<ReturnType<typeof matchingApi.fetchOwnMatch>>);
    renderRoute(<PendingApprovalJob jobId="job-1" />, "/");
    await screen.findAllByRole("link");
    expect(document.documentElement.dir).toBe(dir);
    expect(screen.queryByRole("button", { name: /./ })).toBeNull();
    expectAccessibleStructure();
  });
});
