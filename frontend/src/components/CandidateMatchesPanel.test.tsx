import { act, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as matchingApi from "@/lib/matching/matchingApi";
import type { MatchAdmin } from "@/lib/matching/matchingApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import { CandidateMatchesPanel } from "./CandidateMatchesPanel";

vi.mock("@/lib/matching/matchingApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/matching/matchingApi")>()),
  fetchCandidateMatchesAdmin: vi.fn(),
}));
const api = vi.mocked(matchingApi);

const MATCH: MatchAdmin = {
  record_id: "r1",
  full_name: "Dana Levi",
  lifecycle_state: "Approved_Active",
  score: 74,
  band: "Recommended",
  stale: true,
  computed_at: "2026-11-13T10:00:00Z",
  explanation: {
    reason: "Strong Python.",
    strengths: [],
    gaps: [],
    uncertainties: [],
    components: {},
  },
  job: {
    job_id: "job-7",
    title: "Backend Developer",
    company_name: "Acme",
    location: "Haifa",
    remote: null,
    status: "Open",
  },
};

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("CandidateMatchesPanel", () => {
  it("lists the candidate's score per job, linking to the job's ranking", async () => {
    api.fetchCandidateMatchesAdmin.mockResolvedValue([MATCH]);
    renderWithProviders(<CandidateMatchesPanel recordId="r1" />);

    const link = await screen.findByRole("link", { name: "Backend Developer" });
    expect(link).toHaveAttribute("href", "/admin/jobs/job-7/ranking");
    const panel = screen.getByTestId("candidate-matches");
    expect(panel).toHaveTextContent("Score: 74 / 100");
    expect(panel).toHaveTextContent("Recommended");
    expect(panel).toHaveTextContent("Outdated");
    expect(api.fetchCandidateMatchesAdmin).toHaveBeenCalledWith("r1", "en");
  });

  it("says when the candidate has no scores yet", async () => {
    api.fetchCandidateMatchesAdmin.mockResolvedValue([]);
    renderWithProviders(<CandidateMatchesPanel recordId="r1" />);
    expect(
      await screen.findByText("This candidate has no job scores yet."),
    ).toBeInTheDocument();
  });

  it("renders in Hebrew with a right-to-left document", async () => {
    await act(() => i18n.changeLanguage("he"));
    api.fetchCandidateMatchesAdmin.mockResolvedValue([MATCH]);
    renderWithProviders(<CandidateMatchesPanel recordId="r1" />);
    expect(
      await screen.findByRole("heading", { name: "ציוני התאמה למשרות" }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
    expect(api.fetchCandidateMatchesAdmin).toHaveBeenCalledWith("r1", "he");
  });
});
