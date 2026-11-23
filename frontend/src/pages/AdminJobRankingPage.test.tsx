import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { AxiosError, type AxiosResponse } from "axios";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as matchingApi from "@/lib/matching/matchingApi";
import type { Band, MatchAdmin } from "@/lib/matching/matchingApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import AdminJobRankingPage from "./AdminJobRankingPage";

vi.mock("@/lib/matching/matchingApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/matching/matchingApi")>()),
  fetchJobRanking: vi.fn(),
  fetchShortlist: vi.fn(),
  recommendCandidate: vi.fn(),
  requestRankingRecompute: vi.fn(),
}));
const api = vi.mocked(matchingApi);

function row(
  recordId: string,
  name: string,
  score: number,
  band: Band,
  stale = false,
): MatchAdmin {
  return {
    record_id: recordId,
    full_name: name,
    lifecycle_state: "Approved_Active",
    score,
    band,
    stale,
    computed_at: "2026-11-09T10:00:00Z",
    explanation: {
      reason: `Reason for ${name}`,
      strengths: [],
      gaps: [],
      uncertainties: [],
      components: { required: 40 },
    },
  };
}

const RANKING = [
  row("r1", "Dana Levi", 82, "Recommended"),
  row("r2", "Omar Haddad", 61, "Possible_Fit"),
  row("r3", "Lina Saleh", 40, "Stretch", true),
];

function belowThreshold(score: number, band: Band): AxiosError {
  return new AxiosError("conflict", "ERR_BAD_REQUEST", undefined, undefined, {
    status: 409,
    data: {
      error: {
        code: "below_threshold_confirmation_required",
        message: "confirm",
        detail: { score, band },
      },
    },
  } as AxiosResponse);
}

function renderPage() {
  return renderWithProviders(
    <Routes>
      <Route
        path="/admin/jobs/:jobId/ranking"
        element={<AdminJobRankingPage />}
      />
    </Routes>,
    "/admin/jobs/job-1/ranking",
  );
}

function names(): string[] {
  return screen
    .getAllByTestId("ranking-row")
    .map((tr) => tr.querySelector("a")?.textContent ?? "");
}

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("AdminJobRankingPage", () => {
  it("lists candidates in the ranking order with score and band", async () => {
    api.fetchJobRanking.mockResolvedValue(RANKING);
    api.fetchShortlist.mockResolvedValue([]);
    renderPage();

    await screen.findAllByTestId("ranking-row");
    expect(names()).toEqual(["Dana Levi", "Omar Haddad", "Lina Saleh"]);
    expect(
      screen.getAllByTestId("band-badge").map((b) => b.textContent),
    ).toEqual(["Recommended", "Possible fit", "Stretch"]);
    expect(api.fetchJobRanking).toHaveBeenCalledWith("job-1", null, "en");
  });

  it("filters by band and re-sorts by score", async () => {
    api.fetchJobRanking.mockResolvedValue(RANKING);
    api.fetchShortlist.mockResolvedValue([]);
    renderPage();
    await screen.findAllByTestId("ranking-row");

    fireEvent.change(screen.getByLabelText("Sort by"), {
      target: { value: "scoreAsc" },
    });
    expect(names()).toEqual(["Lina Saleh", "Omar Haddad", "Dana Levi"]);

    api.fetchJobRanking.mockResolvedValue([RANKING[1]]);
    fireEvent.change(screen.getByLabelText("Band"), {
      target: { value: "Possible_Fit" },
    });
    await waitFor(() =>
      expect(api.fetchJobRanking).toHaveBeenLastCalledWith(
        "job-1",
        "Possible_Fit",
        "en",
      ),
    );
    await waitFor(() => expect(names()).toEqual(["Omar Haddad"]));
  });

  it("labels stale results and offers a recompute", async () => {
    api.fetchJobRanking.mockResolvedValue(RANKING);
    api.fetchShortlist.mockResolvedValue([]);
    api.requestRankingRecompute.mockResolvedValue(undefined);
    renderPage();
    await screen.findAllByTestId("ranking-row");

    expect(screen.getByText("Outdated")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Recompute" }));
    await waitFor(() =>
      expect(api.requestRankingRecompute).toHaveBeenCalledWith("job-1"),
    );
  });

  it("asks for confirmation on 409, then confirms below threshold", async () => {
    api.fetchJobRanking.mockResolvedValue(RANKING);
    api.fetchShortlist.mockResolvedValue([]);
    api.recommendCandidate
      .mockRejectedValueOnce(belowThreshold(61, "Possible_Fit"))
      .mockResolvedValueOnce({ record_id: "r2", job_id: "job-1" });
    renderPage();
    await screen.findAllByTestId("ranking-row");

    fireEvent.click(screen.getAllByRole("button", { name: "Recommend" })[1]);
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("Omar Haddad");
    expect(dialog).toHaveTextContent("Possible fit");
    expect(dialog).toHaveTextContent("61");
    expect(api.recommendCandidate).toHaveBeenCalledWith("job-1", "r2", false);

    fireEvent.click(screen.getByRole("button", { name: "Recommend anyway" }));
    await waitFor(() =>
      expect(api.recommendCandidate).toHaveBeenLastCalledWith(
        "job-1",
        "r2",
        true,
      ),
    );
    expect(await screen.findByRole("status")).toHaveTextContent(
      "Omar Haddad was recommended for this job.",
    );
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("sends nothing more when the confirmation is declined", async () => {
    api.fetchJobRanking.mockResolvedValue(RANKING);
    api.fetchShortlist.mockResolvedValue([]);
    api.recommendCandidate.mockRejectedValueOnce(belowThreshold(40, "Stretch"));
    renderPage();
    await screen.findAllByTestId("ranking-row");

    fireEvent.click(screen.getAllByRole("button", { name: "Recommend" })[2]);
    await screen.findByRole("alertdialog");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(api.recommendCandidate).toHaveBeenCalledTimes(1);
    expect(api.recommendCandidate).toHaveBeenCalledWith("job-1", "r3", false);
  });

  it("renders in Arabic with a right-to-left document", async () => {
    await act(() => i18n.changeLanguage("ar"));
    api.fetchJobRanking.mockResolvedValue(RANKING);
    api.fetchShortlist.mockResolvedValue([]);
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "ترتيب المرشّحين للوظيفة" }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
  });
});
