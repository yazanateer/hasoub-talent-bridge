import { act, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { JobAlertAdminCard } from "@/components/jobAlerts/JobAlertAdminCard";
import i18n from "@/i18n";
import * as jobAlertsApi from "@/lib/jobAlerts/jobAlertsApi";
import { apiError } from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/jobAlerts/jobAlertsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobAlerts/jobAlertsApi")>()),
  fetchCandidateJobAlerts: vi.fn(),
}));
const alerts = vi.mocked(jobAlertsApi);

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

const card = () => screen.findByTestId("job-alerts-admin");

describe("JobAlertAdminCard (job-alerts 6.1, 6.2)", () => {
  it("shows on and the last sent date", async () => {
    alerts.fetchCandidateJobAlerts.mockResolvedValue({
      enabled: true,
      last_sent_at: "2026-11-28T07:00:00Z",
    });
    renderWithProviders(<JobAlertAdminCard recordId="rec/1" />);

    const shown = await card();
    await waitFor(() =>
      expect(shown).toHaveTextContent(/On · last sent .*2026/),
    );
    expect(alerts.fetchCandidateJobAlerts).toHaveBeenCalledWith("rec/1");
  });

  it("shows off and none sent yet", async () => {
    alerts.fetchCandidateJobAlerts.mockResolvedValue({
      enabled: false,
      last_sent_at: null,
    });
    renderWithProviders(<JobAlertAdminCard recordId="rec-1" />);
    const shown = await card();
    await waitFor(() => expect(shown).toHaveTextContent("Off · none sent yet"));
  });

  it("shows unavailable when the read fails", async () => {
    alerts.fetchCandidateJobAlerts.mockRejectedValue(
      apiError(503, "unavailable"),
    );
    renderWithProviders(<JobAlertAdminCard recordId="rec-1" />);
    expect(await screen.findByText("Unavailable")).toBeInTheDocument();
  });

  it("is read only: no control to change the setting", async () => {
    alerts.fetchCandidateJobAlerts.mockResolvedValue({
      enabled: true,
      last_sent_at: null,
    });
    renderWithProviders(<JobAlertAdminCard recordId="rec-1" />);
    await screen.findByText("On · none sent yet");
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });

  it.each(["ar", "he"])("renders right to left in %s", async (language) => {
    await act(() => i18n.changeLanguage(language));
    alerts.fetchCandidateJobAlerts.mockResolvedValue({
      enabled: false,
      last_sent_at: null,
    });
    renderWithProviders(<JobAlertAdminCard recordId="rec-1" />);
    const shown = await card();
    await waitFor(() => expect(shown.textContent).toContain(" · "));
    expect(document.documentElement.dir).toBe("rtl");
    expect(shown).not.toHaveTextContent("jobAlerts.");
  });
});
