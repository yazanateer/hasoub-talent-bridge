import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as matchingApi from "@/lib/matching/matchingApi";
import type { CvGuidance, MatchSelf } from "@/lib/matching/matchingApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import CandidateMatchesPage from "./CandidateMatchesPage";

vi.mock("@/lib/matching/matchingApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/matching/matchingApi")>()),
  fetchOwnMatches: vi.fn(),
  fetchOwnGuidance: vi.fn(),
}));
const api = vi.mocked(matchingApi);

function match(
  overrides: Partial<MatchSelf> = {},
  remote: string | null = null,
): MatchSelf {
  return {
    job: {
      job_id: "job-1",
      title: "Backend Developer",
      company_name: "Acme",
      location: "Haifa",
      remote,
      status: "Open",
    },
    score: 61,
    band: "Possible_Fit",
    explanation: {
      reason: "Strong Python, no Docker yet.",
      strengths: [
        {
          requirement: "Python",
          evidence: { kind: "fact", key: "skill_1", snippet: "Python" },
        },
      ],
      gaps: [{ requirement: "Docker", severity: "required" }],
      uncertainties: [
        {
          requirement: "SQL",
          evidence: { kind: "fact", key: "skill_2", snippet: "SQL" },
        },
      ],
    },
    stale: false,
    computed_at: "2026-11-09T10:00:00Z",
    ...overrides,
  };
}

const guidance: CvGuidance = {
  job: null,
  stale: false,
  items: [
    {
      priority: 1,
      title: "Describe a project that used Python",
      why: "Most open jobs ask for Python with context.",
      evidence: null,
    },
  ],
};

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("CandidateMatchesPage", () => {
  it("shows the own score and band for each open job", async () => {
    api.fetchOwnMatches.mockResolvedValue([match()]);
    api.fetchOwnGuidance.mockResolvedValue(guidance);
    renderWithProviders(<CandidateMatchesPage />);

    const card = await screen.findByTestId("match-card");
    expect(within(card).getByText("Backend Developer")).toBeInTheDocument();
    expect(within(card).getByTestId("match-score")).toHaveTextContent(
      "Score: 61 / 100",
    );
    expect(within(card).getByTestId("band-badge")).toHaveTextContent(
      "Possible fit",
    );
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("expands the explanation with strengths, gaps and uncertainties", async () => {
    api.fetchOwnMatches.mockResolvedValue([match()]);
    api.fetchOwnGuidance.mockResolvedValue(guidance);
    renderWithProviders(<CandidateMatchesPage />);

    fireEvent.click(
      await screen.findByRole("button", { name: "Show the explanation" }),
    );
    const explanation = screen.getByTestId("match-explanation");
    expect(explanation).toHaveTextContent("Strong Python, no Docker yet.");
    expect(
      within(explanation).getByRole("heading", { name: "Strengths" }),
    ).toBeInTheDocument();
    expect(explanation).toHaveTextContent("Required: Docker");
    expect(
      within(explanation).getByRole("heading", { name: "Not certain" }),
    ).toBeInTheDocument();
  });

  it("shows general guidance with why each item matters", async () => {
    api.fetchOwnMatches.mockResolvedValue([match()]);
    api.fetchOwnGuidance.mockResolvedValue(guidance);
    renderWithProviders(<CandidateMatchesPage />);

    const panel = await screen.findByTestId("cv-guidance");
    expect(panel).toHaveTextContent("Describe a project that used Python");
    expect(panel).toHaveTextContent(
      "Why it matters: Most open jobs ask for Python with context.",
    );
    expect(api.fetchOwnGuidance).toHaveBeenCalledWith(null, "en");
  });

  it("loads guidance for one job on request", async () => {
    api.fetchOwnMatches.mockResolvedValue([match()]);
    api.fetchOwnGuidance.mockResolvedValue(guidance);
    renderWithProviders(<CandidateMatchesPage />);

    fireEvent.click(
      await screen.findByRole("button", { name: "Tips for this job" }),
    );
    expect(
      await screen.findByRole("heading", {
        name: "Tips for Backend Developer",
      }),
    ).toBeInTheDocument();
    expect(api.fetchOwnGuidance).toHaveBeenCalledWith("job-1", "en");
  });

  it("directs the candidate to confirm the CV first", async () => {
    api.fetchOwnMatches.mockResolvedValue({ status: "cv_not_confirmed" });
    renderWithProviders(<CandidateMatchesPage />);

    expect(await screen.findByTestId("cv-not-confirmed")).toHaveTextContent(
      "Review and confirm your CV first",
    );
    expect(screen.getByRole("link", { name: "Go to your CV" })).toHaveAttribute(
      "href",
      "/candidate/cv",
    );
    expect(screen.queryByTestId("match-card")).not.toBeInTheDocument();
    expect(api.fetchOwnGuidance).not.toHaveBeenCalled();
  });

  it("notes a score that is being updated", async () => {
    api.fetchOwnMatches.mockResolvedValue([match({ stale: true })]);
    api.fetchOwnGuidance.mockResolvedValue(guidance);
    renderWithProviders(<CandidateMatchesPage />);

    const card = await screen.findByTestId("match-card");
    expect(card).toHaveTextContent("This score is being updated.");
  });

  it("renders in Hebrew with a right-to-left document", async () => {
    await act(() => i18n.changeLanguage("he"));
    api.fetchOwnMatches.mockResolvedValue([match({ band: "Recommended" })]);
    api.fetchOwnGuidance.mockResolvedValue(guidance);
    renderWithProviders(<CandidateMatchesPage />);

    expect(
      await screen.findByRole("heading", { name: "ההתאמה שלך למשרות" }),
    ).toBeInTheDocument();
    expect(await screen.findByTestId("band-badge")).toHaveTextContent(
      "מומלץ/ת",
    );
    expect(document.documentElement.dir).toBe("rtl");
    expect(api.fetchOwnMatches).toHaveBeenCalledWith("he");
  });

  it("shows the work mode, and nothing when it is not stated", async () => {
    api.fetchOwnMatches.mockResolvedValue([
      match({}, "hybrid"),
      match({ job: { ...match().job, job_id: "job-2", remote: null } }),
    ]);
    api.fetchOwnGuidance.mockResolvedValue(guidance);
    renderWithProviders(<CandidateMatchesPage />);

    const [first, second] = await screen.findAllByTestId("match-card");
    expect(first).toHaveTextContent("Haifa · Hybrid");
    expect(second).toHaveTextContent("Haifa");
    expect(second).not.toHaveTextContent(/Haifa ·/);
  });

  it("shows the work mode in Hebrew", async () => {
    await act(() => i18n.changeLanguage("he"));
    api.fetchOwnMatches.mockResolvedValue([match({}, "remote")]);
    api.fetchOwnGuidance.mockResolvedValue(guidance);
    renderWithProviders(<CandidateMatchesPage />);

    expect(await screen.findByTestId("match-card")).toHaveTextContent("מרחוק");
  });
});
