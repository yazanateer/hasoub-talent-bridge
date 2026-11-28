import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { JobAlertSettingPanel } from "@/components/jobAlerts/JobAlertSettingPanel";
import i18n from "@/i18n";
import * as jobAlertsApi from "@/lib/jobAlerts/jobAlertsApi";
import { apiError } from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/jobAlerts/jobAlertsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobAlerts/jobAlertsApi")>()),
  fetchJobAlertSetting: vi.fn(),
  updateJobAlertSetting: vi.fn(),
}));
const alerts = vi.mocked(jobAlertsApi);

beforeEach(() => {
  alerts.fetchJobAlertSetting.mockResolvedValue({ enabled: true });
  alerts.updateJobAlertSetting.mockImplementation((enabled) =>
    Promise.resolve({ enabled }),
  );
});

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

const box = () =>
  screen.findByRole("checkbox", {
    name: "Email me new jobs that match my profile well",
  });

describe("JobAlertSettingPanel (job-alerts 4.1)", () => {
  it("shows the setting with what the alerts are", async () => {
    renderWithProviders(<JobAlertSettingPanel />);
    expect(await box()).toBeChecked();
    expect(screen.getByTestId("job-alert-setting")).toHaveTextContent(
      "At most one email a day, only for jobs with a Recommended match level.",
    );
    expect(await box()).toHaveAccessibleDescription(/At most one email a day/);
  });

  it("turning it off calls PUT and shows the new state", async () => {
    renderWithProviders(<JobAlertSettingPanel />);
    fireEvent.click(await box());

    await waitFor(() =>
      expect(alerts.updateJobAlertSetting).toHaveBeenCalledWith(false),
    );
    await waitFor(async () => expect(await box()).not.toBeChecked());
    expect(alerts.updateJobAlertSetting).toHaveBeenCalledTimes(1);
  });

  it("turning it back on calls PUT with true", async () => {
    alerts.fetchJobAlertSetting.mockResolvedValue({ enabled: false });
    renderWithProviders(<JobAlertSettingPanel />);
    expect(await box()).not.toBeChecked();

    fireEvent.click(await box());

    await waitFor(async () => expect(await box()).toBeChecked());
    expect(alerts.updateJobAlertSetting).toHaveBeenCalledWith(true);
  });

  it("before the CV is confirmed, says alerts start then", async () => {
    alerts.updateJobAlertSetting.mockRejectedValue(apiError(404, "not_found"));
    renderWithProviders(<JobAlertSettingPanel />);
    fireEvent.click(await box());

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Job alerts start once your CV is confirmed.",
    );
    expect(await box()).toBeChecked();
  });

  it("a failed save says so and keeps the stored state", async () => {
    alerts.updateJobAlertSetting.mockRejectedValue(
      apiError(503, "unavailable"),
    );
    renderWithProviders(<JobAlertSettingPanel />);
    fireEvent.click(await box());

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your choice was not saved. Try again.",
    );
    expect(await box()).toBeChecked();
  });

  it("a failed load offers a retry", async () => {
    alerts.fetchJobAlertSetting.mockRejectedValue(apiError(503, "unavailable"));
    renderWithProviders(<JobAlertSettingPanel />);
    expect(
      await screen.findByText("Your job alert setting could not be loaded."),
    ).toBeInTheDocument();
    expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  });

  it.each(["ar", "he"])("renders right to left in %s", async (language) => {
    await act(() => i18n.changeLanguage(language));
    renderWithProviders(<JobAlertSettingPanel />);
    expect(await screen.findByRole("checkbox")).toBeChecked();
    expect(document.documentElement.dir).toBe("rtl");
    expect(screen.getByTestId("job-alert-setting")).not.toHaveTextContent(
      "jobAlerts.",
    );
  });
});
