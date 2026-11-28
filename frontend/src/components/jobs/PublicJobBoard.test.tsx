import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import { PublicJobBoard } from "@/components/jobs/PublicJobBoard";
import * as publicJobsApi from "@/lib/jobs/publicJobsApi";
import type { PublicJobCard } from "@/lib/jobs/publicJobsApi";
import { apiError } from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/jobs/publicJobsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobs/publicJobsApi")>()),
  fetchPublicJobs: vi.fn(),
}));
const api = vi.mocked(publicJobsApi);

function card(n: number, extra: Partial<PublicJobCard> = {}): PublicJobCard {
  return {
    id: `job-${n}`,
    title: `Engineer ${n}`,
    company_name: "Acme",
    location: "Haifa",
    is_remote: false,
    seniority: "Mid",
    expiry_date: "2026-12-31",
    referral_available: false,
    ...extra,
  };
}

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("PublicJobBoard", () => {
  it("lists cards with the public fields and links to the public job page", async () => {
    api.fetchPublicJobs.mockResolvedValue({
      items: [
        card(1, { referral_available: true }),
        card(2, { is_remote: true, location: "" }),
      ],
      next_cursor: null,
    });
    renderWithProviders(<PublicJobBoard />);

    const first = await screen.findByRole("link", { name: "Engineer 1" });
    expect(first).toHaveAttribute("href", "/jobs/job-1");
    const cards = screen.getAllByTestId("public-job-card");
    expect(cards).toHaveLength(2);
    expect(cards[0]).toHaveTextContent("Referral available");
    expect(cards[0]).toHaveTextContent("Haifa");
    expect(cards[0]).toHaveTextContent("Mid-level");
    expect(
      screen.getByRole("columnheader", { name: "Closes" }),
    ).toBeInTheDocument();
    expect(cards[1]).not.toHaveTextContent("Referral available");
    expect(cards[1]).toHaveTextContent("Remote");
  });

  it("sends the filters to the server", async () => {
    api.fetchPublicJobs.mockResolvedValue({ items: [], next_cursor: null });
    renderWithProviders(<PublicJobBoard />);
    await screen.findByTestId("public-jobs-empty");

    fireEvent.change(screen.getByLabelText("Title, company or skill"), {
      target: { value: " react " },
    });
    fireEvent.change(screen.getByLabelText("Location"), {
      target: { value: "Tel Aviv" },
    });
    fireEvent.change(screen.getByLabelText("Seniority"), {
      target: { value: "Junior" },
    });
    fireEvent.click(screen.getByRole("checkbox", { name: "Remote only" }));

    await waitFor(() =>
      expect(api.fetchPublicJobs).toHaveBeenLastCalledWith(
        {
          q: "react",
          location: "Tel Aviv",
          is_remote: true,
          seniority: "Junior",
        },
        null,
      ),
    );
  });

  it("says when nothing matches and still offers register and sign in", async () => {
    api.fetchPublicJobs.mockResolvedValue({ items: [], next_cursor: null });
    renderWithProviders(<PublicJobBoard />);

    const empty = await screen.findByTestId("public-jobs-empty");
    expect(empty).toHaveTextContent("There are no open jobs right now.");
    expect(
      screen.getByRole("link", { name: "Create an account" }),
    ).toHaveAttribute("href", "/register");
    expect(screen.getByRole("link", { name: "Sign in" })).toHaveAttribute(
      "href",
      "/sign-in",
    );
  });

  it("shows the error state and keeps the actions", async () => {
    api.fetchPublicJobs.mockRejectedValue(
      apiError(503, "dependency_unavailable"),
    );
    renderWithProviders(<PublicJobBoard />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "The jobs could not be loaded. Try again.",
    );
    expect(screen.getByRole("link", { name: "Sign in" })).toBeInTheDocument();
  });

  it("loads more and moves focus to the first new card", async () => {
    api.fetchPublicJobs
      .mockResolvedValueOnce({ items: [card(1), card(2)], next_cursor: "c1" })
      .mockResolvedValueOnce({ items: [card(3)], next_cursor: null });
    renderWithProviders(<PublicJobBoard />);

    fireEvent.click(await screen.findByRole("button", { name: "Load more" }));

    const third = await screen.findByRole("link", { name: "Engineer 3" });
    expect(api.fetchPublicJobs).toHaveBeenLastCalledWith({}, "c1");
    await waitFor(() => expect(third).toHaveFocus());
    expect(
      screen.queryByRole("button", { name: "Load more" }),
    ).not.toBeInTheDocument();
  });

  it("renders right to left in Arabic", async () => {
    api.fetchPublicJobs.mockResolvedValue({
      items: [card(1)],
      next_cursor: null,
    });
    await act(() => i18n.changeLanguage("ar"));
    renderWithProviders(<PublicJobBoard />);

    expect(
      await screen.findByRole("heading", { name: "وظائف مفتوحة" }),
    ).toBeInTheDocument();
    const link = await screen.findByRole("link", { name: "Engineer 1" });
    expect(link.querySelector("[dir]")).toHaveAttribute("dir", "auto");
  });
});
