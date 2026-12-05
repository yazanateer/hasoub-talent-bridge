import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as externalJobsApi from "@/lib/externalJobs/externalJobsApi";
import AdminExternalIngestionRunsPage from "@/pages/AdminExternalIngestionRunsPage";
import { company, run, runDetail, sourceRun } from "@/test/externalJobFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/externalJobs/externalJobsApi", async (original) => ({
  ...(await original<typeof externalJobsApi>()),
  fetchRuns: vi.fn(),
  fetchRun: vi.fn(),
  fetchTriggerState: vi.fn(),
  fetchCompanies: vi.fn(),
  fetchReviewCount: vi.fn(),
  startRun: vi.fn(),
}));
const api = vi.mocked(externalJobsApi);

beforeEach(() => {
  api.fetchReviewCount.mockResolvedValue(0);
  api.fetchCompanies.mockResolvedValue([company()]);
  api.fetchTriggerState.mockResolvedValue({
    enabled: true,
    active_run_id: null,
  });
  api.fetchRuns.mockResolvedValue([
    run({
      id: "run-2",
      started_at: "2026-12-02T09:00:00Z",
      outcome: null,
      ended_at: null,
      trigger: "manual",
    }),
    run(),
  ]);
  api.fetchRun.mockResolvedValue(
    runDetail({
      source_runs: [
        sourceRun({
          outcome: "failed",
          error_category: "access_denied",
          error_message: "The provider refused access.",
        }),
        sourceRun({
          id: "sr-2",
          outcome: "suspicious",
          error_category: "suspicious",
          error_message:
            "Fewer jobs than expected were returned; presence was left unchanged.",
        }),
      ],
    }),
  );
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("Ingestion runs (external-job-feed 18.3)", () => {
  it("lists runs newest first and opens a run's Source_Runs with their errors", async () => {
    renderWithProviders(<AdminExternalIngestionRunsPage />);
    const rows = await screen.findAllByTestId("ingestion-run-row");
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByTestId("run-outcome")).toHaveTextContent(
      "Running",
    );
    expect(rows[0]).toHaveTextContent("Manual");
    expect(within(rows[1]!).getByTestId("run-outcome")).toHaveTextContent(
      "Partly failed",
    );
    fireEvent.click(
      within(rows[1]!).getByRole("button", { name: "Show sources" }),
    );
    const sourceRows = await screen.findAllByTestId("source-run-row");
    expect(api.fetchRun).toHaveBeenCalledWith("run-1");
    expect(within(sourceRows[0]!).getByTestId("run-error")).toHaveTextContent(
      "Access denied: The provider refused access.",
    );
    expect(within(sourceRows[1]!).getByTestId("run-outcome")).toHaveTextContent(
      "Suspicious",
    );
    expect(sourceRows[0]).toHaveTextContent(
      "4 read, 2 new, 1 changed, 3 to review",
    );
  });

  it("offers Run now for all sources and for one source while enabled", async () => {
    api.startRun.mockResolvedValue({ run_id: "run-3" });
    renderWithProviders(<AdminExternalIngestionRunsPage />);
    const panel = await screen.findByTestId("run-now");
    expect(within(panel).getByRole("status")).toHaveTextContent(
      "No run is in progress.",
    );
    fireEvent.click(
      within(panel).getByRole("button", { name: "Run all sources now" }),
    );
    await waitFor(() => expect(api.startRun).toHaveBeenCalledWith(null));
    const one = within(panel).getByRole("button", {
      name: "Run this source now",
    });
    expect(one).toBeDisabled();
    fireEvent.change(within(panel).getByLabelText("One source"), {
      target: { value: "src-1" },
    });
    fireEvent.click(one);
    await waitFor(() => expect(api.startRun).toHaveBeenCalledWith("src-1"));
  });

  it("shows the active run and disables Run now while it runs", async () => {
    api.fetchTriggerState.mockResolvedValue({
      enabled: true,
      active_run_id: "run-2",
    });
    renderWithProviders(<AdminExternalIngestionRunsPage />);
    expect(await screen.findByTestId("active-run")).toHaveTextContent(
      "A run is in progress (run-2).",
    );
    expect(
      screen.getByRole("button", { name: "Run all sources now" }),
    ).toBeDisabled();
  });

  it("names the active run when a second run is refused", async () => {
    api.startRun.mockRejectedValue(
      new AxiosError("failed", "ERR", undefined, undefined, {
        status: 409,
        statusText: "",
        headers: {},
        config: { headers: new AxiosHeaders() },
        data: {
          error: { code: "ingestion_in_progress", current_status: "run-7" },
        },
      }),
    );
    renderWithProviders(<AdminExternalIngestionRunsPage />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Run all sources now" }),
    );
    expect(await screen.findByTestId("run-now-error")).toHaveTextContent(
      "A run is already in progress (run-7).",
    );
  });

  it("hides Run now while the manual trigger is disabled", async () => {
    api.fetchTriggerState.mockResolvedValue({
      enabled: false,
      active_run_id: null,
    });
    renderWithProviders(<AdminExternalIngestionRunsPage />);
    await screen.findAllByTestId("ingestion-run-row");
    expect(screen.queryByTestId("run-now")).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Run all sources now" }),
    ).not.toBeInTheDocument();
  });
});
