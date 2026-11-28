import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import AdminPipelinePage from "@/pages/AdminPipelinePage";
import * as dashboardApi from "@/lib/dashboard/dashboardApi";
import type { PipelineItem } from "@/lib/dashboard/types";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/dashboard/dashboardApi");
const api = vi.mocked(dashboardApi);

function item(n: number, state: PipelineItem["lifecycle_state"]): PipelineItem {
  return {
    record_id: `r${n}`,
    full_name: `Person ${n}`,
    lifecycle_state: state,
    entered_state_at: "2026-11-01T08:00:00Z",
    last_activity_at: null,
    activity_partial: false,
  };
}

beforeEach(() => {
  window.localStorage.clear();
  api.fetchPipelineCounts.mockResolvedValue({
    counts: {
      Registered: 2,
      Under_Review: 1,
      One_on_One_Scheduled: 0,
      Approved_Active: 0,
      Placed: 0,
    },
  });
  api.fetchPipelinePage.mockImplementation(async (_filters, cursor) =>
    cursor === null
      ? {
          items: [item(1, "Registered"), item(2, "Under_Review")],
          next_cursor: "c1",
        }
      : { items: [item(3, "Registered")], next_cursor: null },
  );
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("Pipeline_View (admin-dashboard-and-analytics 4)", () => {
  it("shows counts over the whole pipeline that stay put while paging", async () => {
    renderWithProviders(<AdminPipelinePage />);
    const counts = await screen.findByTestId("pipeline-counts");
    await waitFor(() =>
      expect(
        counts.querySelector('[data-state="Registered"]'),
      ).toHaveTextContent("2"),
    );
    expect(counts.querySelector('[data-state="Declined"]')).toBeNull();

    fireEvent.click(await screen.findByRole("button", { name: "Load more" }));
    expect(
      await screen.findByRole("link", { name: "Person 3" }),
    ).toBeInTheDocument();
    expect(counts.querySelector('[data-state="Registered"]')).toHaveTextContent(
      "2",
    );
    expect(api.fetchPipelineCounts).toHaveBeenCalledTimes(1);
  });

  it("links each candidate to the file and offers no transition", async () => {
    renderWithProviders(<AdminPipelinePage />);
    expect(
      await screen.findByRole("link", { name: "Person 1" }),
    ).toHaveAttribute("href", "/admin/candidates/r1");
    expect(
      screen.queryByRole("button", { name: /approve|decline|move/i }),
    ).toBeNull();
  });

  it("keeps the board or table choice across a remount", async () => {
    const first = renderWithProviders(<AdminPipelinePage />);
    expect(await screen.findByTestId("pipeline-board")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("tab", { name: "Table" }));
    expect(await screen.findByTestId("pipeline-table")).toBeInTheDocument();
    expect(window.localStorage.getItem("hasoub.admin.pipeline.view")).toBe(
      "table",
    );
    first.unmount();

    renderWithProviders(<AdminPipelinePage />);
    expect(await screen.findByTestId("pipeline-table")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Table" })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("asks for declined candidates only when shown", async () => {
    renderWithProviders(<AdminPipelinePage />);
    await screen.findByRole("link", { name: "Person 1" });
    fireEvent.click(screen.getByRole("checkbox", { name: "Show declined" }));
    await waitFor(() =>
      expect(api.fetchPipelineCounts).toHaveBeenLastCalledWith({
        include_declined: true,
      }),
    );
  });

  it("renders right to left in Arabic", async () => {
    await act(() => i18n.changeLanguage("ar"));
    renderWithProviders(<AdminPipelinePage />);
    const board = await screen.findByTestId("pipeline-board");
    expect(
      within(board).getByRole("region", { name: "مسجّل" }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
  });
});
