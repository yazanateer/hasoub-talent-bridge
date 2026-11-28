import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import i18n from "@/i18n";
import * as jobAlertsApi from "@/lib/jobAlerts/jobAlertsApi";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/jobAlerts/jobAlertsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/jobAlerts/jobAlertsApi")>()),
  stopJobAlerts: vi.fn(),
}));
const alerts = vi.mocked(jobAlertsApi);

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

let counter = 0;
/** A fresh token per test: the page sends one request per token per load. */
const freshToken = () => `token-${(counter += 1)}.sig`;

const open = (search: string) =>
  renderWithProviders(
    <StrictMode>
      <App />
    </StrictMode>,
    `/job-alerts/stop${search}`,
  );

describe("JobAlertStopPage (job-alerts 4.2, 4.5)", () => {
  it("a valid link stops alerts, without a sign-in, and links to the account page", async () => {
    alerts.stopJobAlerts.mockResolvedValue("stopped");
    const token = freshToken();
    open(`?token=${token}`);

    expect(
      await screen.findByText("You will no longer get job alerts."),
    ).toBeInTheDocument();
    expect(alerts.stopJobAlerts).toHaveBeenCalledWith(token);
    expect(
      screen.getByRole("link", { name: "Go to your account page" }),
    ).toHaveAttribute("href", "/account");
  });

  it("posts exactly once, even when StrictMode runs the effect twice", async () => {
    alerts.stopJobAlerts.mockResolvedValue("stopped");
    open(`?token=${freshToken()}`);
    await screen.findByTestId("stop-stopped");
    expect(alerts.stopJobAlerts).toHaveBeenCalledTimes(1);
  });

  it("an unusable link shows the neutral message", async () => {
    alerts.stopJobAlerts.mockResolvedValue("invalid");
    open(`?token=${freshToken()}`);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This link can't be used. You can change job alerts on your account page.",
    );
    expect(screen.queryByTestId("stop-stopped")).not.toBeInTheDocument();
  });

  it.each(["", "?token=", "?token=%20%20"])(
    "no token (%s) shows the neutral message without a request",
    async (search) => {
      open(search);
      expect(await screen.findByTestId("stop-invalid")).toBeInTheDocument();
      expect(alerts.stopJobAlerts).not.toHaveBeenCalled();
    },
  );

  it("a failure offers a retry that posts again", async () => {
    alerts.stopJobAlerts
      .mockRejectedValueOnce(new Error("down"))
      .mockResolvedValueOnce("stopped");
    open(`?token=${freshToken()}`);

    fireEvent.click(await screen.findByRole("button", { name: /try again/i }));

    expect(await screen.findByTestId("stop-stopped")).toBeInTheDocument();
    expect(alerts.stopJobAlerts).toHaveBeenCalledTimes(2);
  });

  it.each(["ar", "he"])("renders right to left in %s", async (language) => {
    await act(() => i18n.changeLanguage(language));
    alerts.stopJobAlerts.mockResolvedValue("stopped");
    open(`?token=${freshToken()}`);
    const stopped = await screen.findByTestId("stop-stopped");
    await waitFor(() => expect(document.documentElement.dir).toBe("rtl"));
    expect(stopped).not.toHaveTextContent("jobAlerts.");
  });
});
