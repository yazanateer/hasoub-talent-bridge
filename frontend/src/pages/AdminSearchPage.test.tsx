import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as matchingApi from "@/lib/matching/matchingApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import AdminSearchPage from "./AdminSearchPage";

vi.mock("@/lib/matching/matchingApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/matching/matchingApi")>()),
  searchCandidates: vi.fn(),
}));
const api = vi.mocked(matchingApi);

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("AdminSearchPage", () => {
  it("sends every filter and the query, and shows results with explanations", async () => {
    api.searchCandidates.mockResolvedValue({
      items: [
        {
          record_id: "r1",
          full_name: "Dana Levi",
          lifecycle_state: "Approved_Active",
          rank_score: 0.9,
          explanation: {
            matched_filters: ["skills", "location"],
            matched_facts: [
              { kind: "fact", key: "skill_3", snippet: "Kubernetes" },
            ],
            job_band: null,
          },
        },
      ],
      total: 1,
      intent: "list",
      no_match: false,
    });
    renderWithProviders(<AdminSearchPage />);

    fireEvent.change(screen.getByLabelText("Skills"), {
      target: { value: "Kubernetes, Python" },
    });
    fireEvent.change(screen.getByLabelText("Location"), {
      target: { value: "Haifa" },
    });
    fireEvent.change(
      screen.getByLabelText("Describe who you are looking for"),
      {
        target: { value: "backend developers" },
      },
    );
    fireEvent.click(screen.getByRole("button", { name: "Search" }));

    expect(await screen.findByTestId("search-hit")).toHaveTextContent(
      "Dana Levi",
    );
    const explanation = screen.getByTestId("search-explanation");
    expect(explanation).toHaveTextContent("Matched filters: Skills, Location");
    expect(explanation).toHaveTextContent("Kubernetes");
    expect(api.searchCandidates).toHaveBeenCalledWith({
      filters: {
        skills: ["Kubernetes", "Python"],
        education: null,
        location: "Haifa",
        lifecycle_state: null,
        min_years: null,
        available: null,
      },
      query: "backend developers",
      page: 1,
      page_size: 25,
    });
  });

  it("states that no candidate matches", async () => {
    api.searchCandidates.mockResolvedValue({
      items: [],
      total: 0,
      intent: "filter",
      no_match: true,
    });
    renderWithProviders(<AdminSearchPage />);

    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByTestId("search-no-match")).toHaveTextContent(
      "No candidate matches this search.",
    );
    expect(screen.queryByTestId("search-hit")).not.toBeInTheDocument();
  });

  it("refuses a query longer than 500 characters", async () => {
    renderWithProviders(<AdminSearchPage />);
    const box = screen.getByLabelText("Describe who you are looking for");
    expect(box).toHaveAttribute("maxLength", "500");

    fireEvent.change(box, { target: { value: "x".repeat(501) } });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(
      await screen.findByText("Use up to 500 characters."),
    ).toBeInTheDocument();
    await waitFor(() => expect(api.searchCandidates).not.toHaveBeenCalled());
  });

  it("renders in Hebrew with a right-to-left document", async () => {
    await act(() => i18n.changeLanguage("he"));
    renderWithProviders(<AdminSearchPage />);
    expect(
      screen.getByRole("heading", { name: "חיפוש מועמדים" }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
  });
});
