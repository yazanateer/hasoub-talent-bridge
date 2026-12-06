import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import i18n from "@/i18n";
import type { Account } from "@/lib/auth/authApi";
import { INTENT_STORAGE_KEY } from "@/lib/auth/returnIntent";
import { RETURN_STORAGE_KEY } from "@/lib/auth/returnLocation";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import * as publicJobsApi from "@/lib/jobs/publicJobsApi";
import type { PublicJob } from "@/lib/jobs/publicJobsApi";
import { apiError } from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();
vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));
vi.mock("@/lib/jobs/publicJobsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobs/publicJobsApi")>()),
  fetchPublicJob: vi.fn(),
  fetchPublicJobs: vi.fn(),
}));
const api = vi.mocked(publicJobsApi);

const JOB: PublicJob = {
  id: "job-1",
  title: "Backend Engineer",
  company_name: "Acme",
  location: "Haifa",
  is_remote: false,
  seniority: "Mid",
  employment_type: "Full_Time",
  description: "Build and run our Python services.",
  required_skills: ["Python"],
  expiry_date: "2026-12-31",
  referral_available: false,
};

afterEach(async () => {
  clearSession();
  window.sessionStorage.clear();
  fetchMe.mockReset();
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

function expectNoFileControls() {
  expect(document.querySelector('input[type="file"]')).toBeNull();
}

describe("MatchMyCvCta on the board", () => {
  it("shows one action and the explanation above the list, with no file control", async () => {
    api.fetchPublicJobs.mockResolvedValue({
      items: [
        {
          id: "job-1",
          title: "Backend Engineer",
          company_name: "Acme",
          location: "Haifa",
          is_remote: false,
          seniority: "Mid",
          expiry_date: "2026-12-31",
          referral_available: false,
        },
      ],
      next_cursor: null,
    });
    renderWithProviders(<App />, "/");

    const link = await screen.findByRole("link", { name: "Backend Engineer" });
    expect(screen.getAllByRole("button", { name: "Match my CV" })).toHaveLength(
      1,
    );
    const cta = screen.getByTestId("match-my-cv-cta");
    expect(cta).toHaveTextContent("You need an account");
    expect(cta).toHaveTextContent("upload your CV and confirm it");
    expect(cta).toHaveTextContent("only after you confirm your CV");
    expect(cta).not.toHaveTextContent(/score|%|percent/i);
    expect(
      cta.compareDocumentPosition(link) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expectNoFileControls();
    expect(screen.queryByTestId("match-my-cv-notice")).not.toBeInTheDocument();
  });

  it("stores the CV page with the match_my_cv intent and opens registration", async () => {
    api.fetchPublicJobs.mockResolvedValue({ items: [], next_cursor: null });
    renderWithProviders(<App />, "/");

    fireEvent.click(await screen.findByRole("button", { name: "Match my CV" }));

    expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBe(
      "/candidate/cv",
    );
    expect(
      JSON.parse(window.sessionStorage.getItem(INTENT_STORAGE_KEY) ?? "null"),
    ).toEqual({ intent: "match_my_cv", path: "/candidate/cv" });
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Create your account",
      }),
    ).toBeInTheDocument();
    expectNoFileControls();
  });

  it("keeps the action when the list fails to load", async () => {
    api.fetchPublicJobs.mockRejectedValue(
      apiError(503, "dependency_unavailable"),
    );
    renderWithProviders(<App />, "/");

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Match my CV" })).toHaveLength(
      1,
    );
  });

  it("shows a notice and keeps the action when an earlier attempt did not finish", async () => {
    api.fetchPublicJobs.mockResolvedValue({ items: [], next_cursor: null });
    window.sessionStorage.setItem(RETURN_STORAGE_KEY, "/candidate/cv");
    window.sessionStorage.setItem(
      INTENT_STORAGE_KEY,
      JSON.stringify({ intent: "match_my_cv", path: "/candidate/cv" }),
    );
    renderWithProviders(<App />, "/");

    expect(await screen.findByTestId("match-my-cv-notice")).toHaveTextContent(
      "Sign-in did not complete",
    );
    expect(screen.getByRole("button", { name: "Match my CV" })).toBeEnabled();
  });

  it("is absent for a signed-in user, who sees their own home", async () => {
    setTokens({ accessToken: "t", refreshToken: null });
    fetchMe.mockResolvedValue({
      id: "a",
      email: "admin@example.org",
      role: "HL_Admin",
      account_state: "Active",
      created_at: "2026-10-01T00:00:00Z",
    } as Account);
    renderWithProviders(<App />, "/");

    expect(
      await screen.findByRole("heading", { name: "Admin home" }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("match-my-cv-cta")).not.toBeInTheDocument();
  });
});

describe("MatchMyCvCta on the job page", () => {
  it("shows one action before the job description, with the explanation", async () => {
    api.fetchPublicJob.mockResolvedValue(JOB);
    renderWithProviders(<App />, "/jobs/job-1");

    const description = await screen.findByText(
      "Build and run our Python services.",
    );
    expect(screen.getAllByRole("button", { name: "Match my CV" })).toHaveLength(
      1,
    );
    const cta = screen.getByTestId("match-my-cv-cta");
    expect(cta).toHaveTextContent("only after you confirm your CV");
    expect(
      cta.compareDocumentPosition(description) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expectNoFileControls();
  });

  it("stores the CV page and intent, replacing the job target", async () => {
    api.fetchPublicJob.mockResolvedValue(JOB);
    renderWithProviders(<App />, "/jobs/job-1");

    fireEvent.click(await screen.findByRole("button", { name: "Match my CV" }));

    expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBe(
      "/candidate/cv",
    );
    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Create your account",
      }),
    ).toBeInTheDocument();
  });

  it("stores the target when the Visitor chooses the sign-in link", async () => {
    api.fetchPublicJob.mockResolvedValue(JOB);
    renderWithProviders(<App />, "/jobs/job-1");

    const cta = await screen.findByTestId("match-my-cv-cta");
    fireEvent.click(
      cta.querySelector('a[href="/sign-in"]') as HTMLAnchorElement,
    );

    expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBe(
      "/candidate/cv",
    );
    expect(
      await screen.findByRole("heading", { level: 1, name: "Sign in" }),
    ).toBeInTheDocument();
  });
});
