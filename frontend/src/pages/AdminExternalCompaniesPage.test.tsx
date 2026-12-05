import {
  act,
  fireEvent,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as externalJobsApi from "@/lib/externalJobs/externalJobsApi";
import AdminExternalCompaniesPage from "@/pages/AdminExternalCompaniesPage";
import { company, source } from "@/test/externalJobFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/externalJobs/externalJobsApi", async (original) => ({
  ...(await original<typeof externalJobsApi>()),
  fetchCompanies: vi.fn(),
  fetchReviewCount: vi.fn(),
  disableSource: vi.fn(),
  enableSource: vi.fn(),
}));
const api = vi.mocked(externalJobsApi);

beforeEach(() => {
  api.fetchReviewCount.mockResolvedValue(3);
  api.fetchCompanies.mockResolvedValue([
    company({
      sources: [
        source(),
        source({
          id: "src-2",
          source_identifier: "acme-eu",
          enabled: false,
          latest_approval: null,
          last_source_run: {
            id: "sr-2",
            ingestion_run_id: "run-1",
            outcome: "suspicious",
            started_at: "2026-12-01T09:00:00Z",
            ended_at: "2026-12-01T09:01:00Z",
            error_category: "suspicious",
            error_message:
              "Fewer jobs than expected were returned; presence was left unchanged.",
          },
        }),
      ],
    }),
    company({ id: "co-2", display_name: "مختبرات حاسوب", sources: [] }),
  ]);
});

afterEach(async () => {
  vi.resetAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("External companies and sources (external-job-feed 18.1)", () => {
  it("lists each source with provider, state and last read", async () => {
    renderWithProviders(<AdminExternalCompaniesPage />);
    const rows = await screen.findAllByTestId("external-source-row");
    expect(rows).toHaveLength(3);
    expect(
      within(rows[0]!).getByRole("link", { name: "Acme" }),
    ).toHaveAttribute("href", "/admin/external-jobs/companies/co-1");
    expect(rows[0]).toHaveTextContent("Greenhouse");
    expect(within(rows[0]!).getByTestId("source-status")).toHaveTextContent(
      "Enabled",
    );
    expect(within(rows[0]!).getByTestId("run-outcome")).toHaveTextContent(
      "Succeeded",
    );
    expect(within(rows[1]!).getByTestId("source-status")).toHaveTextContent(
      "Awaiting approval",
    );
    expect(within(rows[1]!).getByTestId("run-error")).toHaveTextContent(
      "Suspicious: Fewer jobs than expected were returned",
    );
    expect(rows[2]).toHaveTextContent("No sources yet");
  });

  it("shows the empty state with the next action", async () => {
    api.fetchCompanies.mockResolvedValue([]);
    renderWithProviders(<AdminExternalCompaniesPage />);
    expect(await screen.findByText("No companies yet")).toBeInTheDocument();
    expect(
      screen.getAllByRole("link", { name: "Add company" }).length,
    ).toBeGreaterThan(0);
  });

  it("shows a translated error with retry", async () => {
    api.fetchCompanies.mockRejectedValue(new Error("down"));
    renderWithProviders(<AdminExternalCompaniesPage />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Something went wrong. Try again.");
    api.fetchCompanies.mockResolvedValue([company()]);
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findAllByTestId("external-source-row")).toHaveLength(1);
  });

  it("asks before disabling and disables only on confirm", async () => {
    api.disableSource.mockResolvedValue({
      ...source({ enabled: false }),
      approvals: [],
      audit: [],
    });
    renderWithProviders(<AdminExternalCompaniesPage />);
    const rows = await screen.findAllByTestId("external-source-row");
    const trigger = within(rows[0]!).getByRole("button", { name: "Disable" });
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("alertdialog");
    expect(dialog).toHaveTextContent("Acme (acme) will not be read");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await waitFor(() =>
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument(),
    );
    expect(api.disableSource).not.toHaveBeenCalled();

    fireEvent.click(trigger);
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Disable",
      }),
    );
    await waitFor(() =>
      expect(api.disableSource).toHaveBeenCalledWith("co-1", "src-1"),
    );
  });

  it("re-enables a disabled, approved source without a dialog", async () => {
    api.fetchCompanies.mockResolvedValue([
      company({ sources: [source({ enabled: false })] }),
    ]);
    api.enableSource.mockResolvedValue({
      ...source(),
      approvals: [],
      audit: [],
    });
    renderWithProviders(<AdminExternalCompaniesPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Enable" }));
    await waitFor(() =>
      expect(api.enableSource).toHaveBeenCalledWith("co-1", "src-1"),
    );
  });
});
