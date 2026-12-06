import { act, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as cvApi from "@/lib/cv/cvApi";
import type { CvDocument } from "@/lib/cv/cvApi";
import * as matchingApi from "@/lib/matching/matchingApi";
import type { CvGuidance, MatchSelf } from "@/lib/matching/matchingApi";
import {
  INTENT_STORAGE_KEY,
  rememberReturnTarget,
} from "@/lib/auth/returnIntent";
import { renderWithProviders } from "@/test/renderWithProviders";

import CandidateMatchesPage from "./CandidateMatchesPage";

vi.mock("@/lib/matching/matchingApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/matching/matchingApi")>()),
  fetchOwnMatches: vi.fn(),
  fetchOwnGuidance: vi.fn(),
}));
vi.mock("@/lib/cv/cvApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/cv/cvApi")>()),
  fetchOwnCv: vi.fn(),
}));
const api = vi.mocked(matchingApi);
const cvMock = vi.mocked(cvApi);

function cvDoc(confirmedAt: string | null): CvDocument {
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

beforeEach(() => {
  cvMock.fetchOwnCv.mockResolvedValue(cvDoc("2020-01-01T00:00:00Z"));
});

afterEach(async () => {
  vi.useRealTimers();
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

  describe("advisory sentence", () => {
    const bands = ["Recommended", "Possible_Fit", "Stretch"] as const;
    const sentences = {
      en: "The band is a guide, not a gate. It never decides whether you can apply.",
      ar: "الفئة دليل وليست شرطًا. وهي لا تحدد أبدًا ما إذا كان بإمكانك التقديم.",
      he: "הדירוג הוא הכוונה ולא תנאי. הוא לעולם לא קובע אם אפשר להגיש מועמדות.",
    } as const;
    it.each(["en", "ar", "he"] as const)(
      "shows beside every band in %s",
      async (lang) => {
        await act(() => i18n.changeLanguage(lang));
        api.fetchOwnMatches.mockResolvedValue(
          bands.map((band, i) =>
            match({
              band,
              job: { ...match().job, job_id: `job-${i}` },
            }),
          ),
        );
        api.fetchOwnGuidance.mockResolvedValue(guidance);
        renderWithProviders(<CandidateMatchesPage />);
        const cards = await screen.findAllByTestId("match-card");
        expect(cards).toHaveLength(3);
        for (const card of cards) {
          expect(within(card).getByTestId("band-guide")).toHaveTextContent(
            sentences[lang],
          );
        }
      },
    );
    it("offers the same actions at every band", async () => {
      api.fetchOwnMatches.mockResolvedValue(
        bands.map((band, i) =>
          match({ band, job: { ...match().job, job_id: `job-${i}` } }),
        ),
      );
      api.fetchOwnGuidance.mockResolvedValue(guidance);
      renderWithProviders(<CandidateMatchesPage />);
      const cards = await screen.findAllByTestId("match-card");
      const actions = cards.map((card) =>
        [
          ...within(card).queryAllByRole("button"),
          ...within(card).queryAllByRole("link"),
        ].map((el) => `${el.tagName}:${el.textContent}`),
      );
      expect(actions[0]).toEqual(actions[1]);
      expect(actions[1]).toEqual(actions[2]);
      for (const card of cards) {
        expect(card).not.toHaveTextContent(/interview|offer|hire/i);
      }
    });
  });
  it("clears the stored Intent once the page shows", async () => {
    rememberReturnTarget("/candidate/cv", "match_my_cv");
    expect(window.sessionStorage.getItem(INTENT_STORAGE_KEY)).not.toBeNull();
    api.fetchOwnMatches.mockResolvedValue([match()]);
    api.fetchOwnGuidance.mockResolvedValue(guidance);
    renderWithProviders(<CandidateMatchesPage />);
    await screen.findByTestId("match-card");
    expect(window.sessionStorage.getItem(INTENT_STORAGE_KEY)).toBeNull();
  });

  describe("being prepared and failure", () => {
    const flush = () => act(() => vi.advanceTimersByTimeAsync(0));
    const tick = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

    function setup(confirmedAgoMs: number) {
      vi.useFakeTimers({ shouldAdvanceTime: false });
      cvMock.fetchOwnCv.mockResolvedValue(
        cvDoc(new Date(Date.now() - confirmedAgoMs).toISOString()),
      );
      api.fetchOwnGuidance.mockResolvedValue(guidance);
    }

    it("polls every 3 seconds, replaces the state with the Matches, then stops", async () => {
      setup(60_000);
      api.fetchOwnMatches.mockResolvedValue([]);
      renderWithProviders(<CandidateMatchesPage />);
      await flush();
      expect(screen.getByTestId("matches-preparing")).toHaveAttribute(
        "role",
        "status",
      );
      expect(screen.queryByTestId("match-card")).not.toBeInTheDocument();
      expect(
        screen.queryByText("There are no open jobs right now."),
      ).toBeNull();
      expect(api.fetchOwnMatches).toHaveBeenCalledTimes(1);

      await tick(3_000);
      expect(api.fetchOwnMatches).toHaveBeenCalledTimes(2);

      api.fetchOwnMatches.mockResolvedValue([match()]);
      await tick(3_000);
      await tick(100);
      expect(screen.getByTestId("match-card")).toBeInTheDocument();
      expect(screen.queryByTestId("matches-preparing")).toBeNull();
      const calls = api.fetchOwnMatches.mock.calls.length;
      await tick(30_000);
      expect(api.fetchOwnMatches).toHaveBeenCalledTimes(calls);
    });

    it("shows the empty message and stops polling when the window expires", async () => {
      setup(9 * 60_000 + 50_000);
      api.fetchOwnMatches.mockResolvedValue([]);
      renderWithProviders(<CandidateMatchesPage />);
      await flush();
      expect(screen.getByTestId("matches-preparing")).toBeInTheDocument();
      await tick(11_000);
      expect(screen.queryByTestId("matches-preparing")).toBeNull();
      expect(
        screen.getByText("There are no open jobs right now."),
      ).toBeInTheDocument();
      const calls = api.fetchOwnMatches.mock.calls.length;
      await tick(30_000);
      expect(api.fetchOwnMatches).toHaveBeenCalledTimes(calls);
    });

    it("shows the empty message at once for an old confirmation, without polling", async () => {
      setup(30 * 60_000);
      api.fetchOwnMatches.mockResolvedValue([]);
      renderWithProviders(<CandidateMatchesPage />);
      await flush();
      expect(
        screen.getByText("There are no open jobs right now."),
      ).toBeInTheDocument();
      await tick(10_000);
      expect(api.fetchOwnMatches).toHaveBeenCalledTimes(1);
    });

    it("shows no entries or scores when the CV is not confirmed", async () => {
      setup(60_000);
      api.fetchOwnMatches.mockResolvedValue({ status: "cv_not_confirmed" });
      renderWithProviders(<CandidateMatchesPage />);
      await flush();
      expect(screen.getByTestId("cv-not-confirmed")).toBeInTheDocument();
      expect(screen.queryByTestId("match-card")).toBeNull();
      expect(screen.queryByTestId("match-score")).toBeNull();
      expect(screen.queryByTestId("matches-preparing")).toBeNull();
      await tick(10_000);
      expect(api.fetchOwnMatches).toHaveBeenCalledTimes(1);
    });

    it("shows an error with retry, never an empty list, and retries once per click", async () => {
      setup(60_000);
      api.fetchOwnMatches.mockRejectedValue(
        Object.assign(new Error("boom"), { code: "internal_error" }),
      );
      renderWithProviders(<CandidateMatchesPage />);
      await flush();
      const error = screen.getByTestId("matches-error");
      expect(error).toHaveAttribute("role", "alert");
      expect(error).toHaveTextContent("Matches are not available now.");
      expect(error).not.toHaveTextContent(/internal_error|boom/);
      expect(screen.queryByTestId("match-card")).toBeNull();
      expect(screen.queryByTestId("match-score")).toBeNull();
      expect(
        screen.queryByText("There are no open jobs right now."),
      ).toBeNull();
      expect(api.fetchOwnMatches).toHaveBeenCalledTimes(1);

      let release: (value: MatchSelf[]) => void = () => undefined;
      api.fetchOwnMatches.mockReturnValue(
        new Promise<MatchSelf[]>((resolve) => {
          release = resolve;
        }),
      );
      fireEvent.click(screen.getByRole("button", { name: "Try again" }));
      await flush();
      expect(api.fetchOwnMatches).toHaveBeenCalledTimes(2);
      expect(screen.getByRole("status")).toHaveTextContent("Loading");
      expect(screen.queryByTestId("matches-error")).toBeNull();
      await act(async () => release([match()]));
      await flush();
      expect(screen.getByTestId("match-card")).toBeInTheDocument();
    });

    it("treats a timed-out call as a failure with retry", async () => {
      setup(60_000);
      api.fetchOwnMatches.mockRejectedValue(
        Object.assign(new Error("timeout of 10000ms exceeded"), {
          isAxiosError: true,
          code: "ECONNABORTED",
        }),
      );
      renderWithProviders(<CandidateMatchesPage />);
      await flush();
      const error = screen.getByTestId("matches-error");
      expect(error).not.toHaveTextContent(/ECONNABORTED|timeout of/);
      expect(
        within(error).getByRole("button", { name: "Try again" }),
      ).toBeInTheDocument();
    });
  });
});
