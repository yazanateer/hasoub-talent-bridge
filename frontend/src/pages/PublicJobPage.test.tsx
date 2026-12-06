import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import App from "@/App";
import type { Account } from "@/lib/auth/authApi";
import {
  RETURN_STORAGE_KEY,
  postSignInDestination,
} from "@/lib/auth/returnLocation";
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
  required_skills: ["Python", "SQL"],
  expiry_date: "2026-12-31",
  referral_available: true,
};

function account(role: Account["role"]): Account {
  return {
    id: "a",
    email: "someone@example.org",
    role,
    account_state: "Active",
    created_at: "2026-10-01T00:00:00Z",
  } as Account;
}

afterEach(async () => {
  clearSession();
  window.sessionStorage.clear();
  fetchMe.mockReset();
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("PublicJobPage", () => {
  it("shows the public fields, no company link, and the page title", async () => {
    api.fetchPublicJob.mockResolvedValue(JOB);
    renderWithProviders(<App />, "/jobs/job-1");

    expect(
      await screen.findByRole("heading", {
        level: 1,
        name: "Backend Engineer",
      }),
    ).toBeInTheDocument();
    expect(api.fetchPublicJob).toHaveBeenCalledWith("job-1");
    expect(
      screen.getByText("Build and run our Python services."),
    ).toBeInTheDocument();
    expect(screen.getByText("Python, SQL")).toBeInTheDocument();
    expect(screen.getByTestId("referral-available")).toBeInTheDocument();
    for (const link of screen.queryAllByRole("link")) {
      expect(link.getAttribute("href") ?? "").not.toMatch(/^https?:/);
    }
    await waitFor(() =>
      expect(document.title).toContain("Backend Engineer · Acme"),
    );
  });

  it.each([
    ["Register to apply", "/register"],
    ["I have an account, sign in", "/sign-in"],
  ])("%s keeps the job to come back to", async (name, path) => {
    api.fetchPublicJob.mockResolvedValue(JOB);
    renderWithProviders(<App />, "/jobs/job-1");

    fireEvent.click(await screen.findByRole("button", { name }));

    expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBe(
      "/candidate/jobs/job-1",
    );
    if (path === "/sign-in") {
      expect(
        await screen.findByRole("heading", { level: 1, name: "Sign in" }),
      ).toBeInTheDocument();
    } else {
      expect(
        await screen.findByRole("heading", {
          level: 1,
          name: "Create your account",
        }),
      ).toBeInTheDocument();
    }
  });

  it("after sign-in a Candidate lands on the job; other roles on their home", () => {
    expect(postSignInDestination("Candidate", "/candidate/jobs/job-1")).toBe(
      "/candidate/jobs/job-1",
    );
    expect(postSignInDestination("HL_Admin", "/candidate/jobs/job-1")).toBe(
      "/admin",
    );
    expect(postSignInDestination("Referrer", "/candidate/jobs/job-1")).toBe(
      "/home",
    );
    expect(postSignInDestination("Candidate", "https://evil.example/x")).toBe(
      "/home",
    );
    expect(postSignInDestination("Candidate", "//evil.example")).toBe("/home");
  });

  it("shows the no-longer-open view with a link back to the board", async () => {
    api.fetchPublicJob.mockRejectedValue(apiError(404, "job_not_open"));
    api.fetchPublicJobs.mockResolvedValue({ items: [], next_cursor: null });
    renderWithProviders(<App />, "/jobs/job-9");

    expect(await screen.findByTestId("job-not-open")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        level: 1,
        name: "This job is no longer open",
      }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Back to all jobs" }),
    ).toHaveAttribute("href", "/");
    expect(
      screen.queryByRole("button", { name: "Register to apply" }),
    ).not.toBeInTheDocument();
  });

  it("shows exactly one Request referral entry on a Referral_Job, with no Referrer detail", async () => {
    api.fetchPublicJob.mockResolvedValue(JOB);
    renderWithProviders(<App />, "/jobs/job-1");

    expect(await screen.findAllByTestId("request-referral-cta")).toHaveLength(
      1,
    );
    expect(
      screen.getAllByRole("button", { name: "Request referral" }),
    ).toHaveLength(1);
    expect(
      screen.getByRole("button", { name: "Register to apply" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "I have an account, sign in" }),
    ).toBeInTheDocument();
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/referrer/i);
    for (const link of screen.queryAllByRole("link")) {
      expect(link.getAttribute("href") ?? "").not.toMatch(/^(https?:|mailto:)/);
    }
  });

  it("shows no Request referral entry on an HL-posted job", async () => {
    api.fetchPublicJob.mockResolvedValue({ ...JOB, referral_available: false });
    renderWithProviders(<App />, "/jobs/job-1");

    expect(
      await screen.findByRole("button", { name: "Register to apply" }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("request-referral-cta")).toBeNull();
    expect(
      screen.queryByRole("button", { name: "Request referral" }),
    ).toBeNull();
  });

  it("renders the page without the entry or an error when the flag is absent", async () => {
    const { referral_available: _flag, ...rest } = JOB;
    void _flag;
    api.fetchPublicJob.mockResolvedValue(rest as unknown as PublicJob);
    renderWithProviders(<App />, "/jobs/job-1");

    expect(
      await screen.findByRole("button", { name: "Register to apply" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Python, SQL")).toBeInTheDocument();
    expect(screen.queryByTestId("request-referral-cta")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("sends a signed-in HL_Admin home without asking for the public job", async () => {
    setTokens({ accessToken: "t", refreshToken: null });
    fetchMe.mockResolvedValue(account("HL_Admin"));
    renderWithProviders(<App />, "/jobs/job-1");

    expect(
      await screen.findByRole("heading", { name: "Admin home" }),
    ).toBeInTheDocument();
    expect(api.fetchPublicJob).not.toHaveBeenCalled();
  });
});
