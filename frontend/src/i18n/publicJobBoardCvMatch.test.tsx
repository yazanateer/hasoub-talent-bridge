import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "@/App";
import { MatchMyCvCta } from "@/components/jobs/MatchMyCvCta";
import i18n from "@/i18n";
import { RETURN_STORAGE_KEY } from "@/lib/auth/returnLocation";
import { INTENT_STORAGE_KEY } from "@/lib/auth/returnIntent";
import { clearSession } from "@/lib/auth/sessionStore";
import * as publicJobsApi from "@/lib/jobs/publicJobsApi";
import type { PublicJob } from "@/lib/jobs/publicJobsApi";
import { renderWithProviders } from "@/test/renderWithProviders";

// public-job-board-cv-match 9.1: requirements 13.1, 13.3, 13.4, 13.5, 15.9.
vi.mock("@/lib/jobs/publicJobsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobs/publicJobsApi")>()),
  fetchPublicJob: vi.fn(),
  fetchPublicJobs: vi.fn(),
}));
const api = vi.mocked(publicJobsApi);

const TITLE = "مهندس Backend – Senior (Python/SQL)";
const DESCRIPTION = "שלום world, בונים שירותים.\nשורה שנייה: C++ & <b>x</b>";
const JOB: PublicJob = {
  id: "job-1",
  title: TITLE,
  company_name: "Acme חברה",
  location: "Haifa",
  is_remote: false,
  seniority: "Mid",
  employment_type: "Full_Time",
  description: DESCRIPTION,
  required_skills: ["Python", "SQL"],
  expiry_date: "2026-12-31",
  referral_available: true,
};
const RAW_KEY = /\b(publicJobs|matching|jobs|candidate|common)\.[A-Za-z]+\.\w+/;

afterEach(async () => {
  clearSession();
  window.sessionStorage.clear();
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

async function switchTo(language: string): Promise<number> {
  const started = performance.now();
  await act(() => i18n.changeLanguage(language));
  return performance.now() - started;
}

describe("public-job-board-cv-match i18n", () => {
  it.each([
    ["en", "ltr"],
    ["ar", "rtl"],
    ["he", "rtl"],
  ] as const)("shows no raw key in %s (13.1)", async (language, dir) => {
    api.fetchPublicJob.mockResolvedValue(JOB);
    await act(() => i18n.changeLanguage(language));
    renderWithProviders(<App />, "/jobs/job-1");
    await screen.findByRole("heading", { level: 1 });
    expect(document.documentElement.dir).toBe(dir);
    expect(document.body.textContent ?? "").not.toMatch(RAW_KEY);
    // Accessible names of the entries are translated, not keys.
    fireEvent.click(
      screen.getByRole("button", {
        name: i18n.t("publicJobs.referral.action"),
      }),
    );
    for (const element of document.body.querySelectorAll("[aria-label]")) {
      expect(element.getAttribute("aria-label")).not.toMatch(RAW_KEY);
    }
    expect(document.body.textContent ?? "").not.toMatch(RAW_KEY);
  });

  it("switching language after Request referral updates strings and direction and keeps the pair (13.3)", async () => {
    api.fetchPublicJob.mockResolvedValue(JOB);
    renderWithProviders(<App />, "/jobs/job-1");
    fireEvent.click(
      await screen.findByRole("button", { name: "Request referral" }),
    );
    const pair = [
      window.sessionStorage.getItem(RETURN_STORAGE_KEY),
      window.sessionStorage.getItem(INTENT_STORAGE_KEY),
    ];
    expect(pair[1]).toContain("request_referral");
    for (const language of ["ar", "he", "en"] as const) {
      const elapsed = await switchTo(language);
      expect(elapsed).toBeLessThan(1000);
      expect(
        await screen.findByRole("button", {
          name: i18n.t("publicJobs.referral.action", { lng: language }),
        }),
      ).toBeInTheDocument();
      expect(document.documentElement.dir).toBe(
        language === "en" ? "ltr" : "rtl",
      );
      expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBe(pair[0]);
      expect(window.sessionStorage.getItem(INTENT_STORAGE_KEY)).toBe(pair[1]);
    }
  });

  it("switching language after Match my CV updates strings and direction and keeps the pair (13.3)", async () => {
    renderWithProviders(<MatchMyCvCta />);
    fireEvent.click(screen.getByRole("button", { name: "Match my CV" }));
    const pair = [
      window.sessionStorage.getItem(RETURN_STORAGE_KEY),
      window.sessionStorage.getItem(INTENT_STORAGE_KEY),
    ];
    expect(pair[0]).toBe("/candidate/cv");
    expect(pair[1]).toContain("match_my_cv");
    for (const language of ["he", "ar", "en"] as const) {
      const elapsed = await switchTo(language);
      expect(elapsed).toBeLessThan(1000);
      expect(
        screen.getByText(
          i18n.t("publicJobs.matchMyCv.accountNeeded", { lng: language }),
        ),
      ).toBeInTheDocument();
      expect(document.documentElement.dir).toBe(
        language === "en" ? "ltr" : "rtl",
      );
      expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBe(pair[0]);
      expect(window.sessionStorage.getItem(INTENT_STORAGE_KEY)).toBe(pair[1]);
    }
  });

  it.each(["en", "ar", "he"])(
    "renders the job text unaltered, each block in its own direction, in %s (13.4)",
    async (language) => {
      api.fetchPublicJob.mockResolvedValue(JOB);
      await act(() => i18n.changeLanguage(language));
      renderWithProviders(<App />, "/jobs/job-1");
      const heading = await screen.findByRole("heading", { level: 1 });
      expect(heading.textContent).toBe(TITLE);
      expect(heading.querySelector("[dir='auto']")?.textContent).toBe(TITLE);
      const description = screen.getByText(
        (_, node) => node?.textContent === DESCRIPTION && node.tagName === "P",
      );
      expect(description).toHaveAttribute("dir", "auto");
      expect(document.body.innerHTML).not.toContain("<b>x</b>");
    },
  );

  it("falls back to English for the missing key only (13.5)", async () => {
    const onlyEnglish = "testOnly.englishOnly";
    i18n.addResource("en", "translation", onlyEnglish, "English only text");
    try {
      await act(() => i18n.changeLanguage("ar"));
      expect(i18n.t(onlyEnglish)).toBe("English only text");
      expect(i18n.t("publicJobs.matchMyCv.action")).not.toBe("Match my CV");
      renderWithProviders(<MatchMyCvCta />);
      expect(document.documentElement.dir).toBe("rtl");
      expect(
        screen.getByRole("button", {
          name: i18n.t("publicJobs.matchMyCv.action"),
        }),
      ).toBeInTheDocument();
    } finally {
      i18n.removeResourceBundle("en", "translation");
      i18n.addResourceBundle(
        "en",
        "translation",
        (await import("./en.json")).default,
      );
    }
  });
});
