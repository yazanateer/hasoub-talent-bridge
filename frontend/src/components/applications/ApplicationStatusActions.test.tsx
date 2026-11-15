import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import { ApplicationStatusActions } from "@/components/applications/ApplicationStatusActions";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import type { ApplicationStatus } from "@/lib/applications/schemas";
import { CANDIDATE_APPLICATIONS_QUERY_KEY } from "@/lib/applications/useCandidateApplications";
import { apiError, candidateApplication } from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

vi.mock("@/lib/applications/applicationsApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/applications/applicationsApi")
  >()),
  reportOwnStatus: vi.fn(),
}));
const api = vi.mocked(applicationsApi);

afterEach(() => vi.resetAllMocks());

function names(): string[] {
  return screen
    .getAllByRole("button")
    .map((button) => button.textContent ?? "");
}

describe("ApplicationStatusActions", () => {
  it("shows I submitted for an Interested application", () => {
    renderWithProviders(
      <ApplicationStatusActions
        application={candidateApplication("Interested")}
      />,
    );
    expect(
      screen.getByRole("button", { name: "I submitted my application" }),
    ).toBeEnabled();
    expect(names()).toEqual(["I submitted my application", "Withdraw"]);
    expect(screen.getByRole("group", { name: "Update status" })).toBeVisible();
  });

  it.each<[ApplicationStatus, string[]]>([
    ["Submitted", ["I have an interview", "I was rejected", "Withdraw"]],
    ["Interviewing", ["I received an offer", "I was rejected", "Withdraw"]],
    ["Offer", ["I was hired", "Withdraw", "I declined the offer"]],
  ])("renders the buttons from allowed_statuses for %s", (status, expected) => {
    renderWithProviders(
      <ApplicationStatusActions application={candidateApplication(status)} />,
    );
    expect(names()).toEqual(expected);
  });

  it("renders exactly what the server allows, not a local table", () => {
    renderWithProviders(
      <ApplicationStatusActions
        application={candidateApplication("Submitted", {
          allowed_statuses: ["Hired"],
        })}
      />,
    );
    expect(names()).toEqual(["I was hired"]);
  });

  it("shows a visible reactivation group for a Stale application", () => {
    renderWithProviders(
      <ApplicationStatusActions application={candidateApplication("Stale")} />,
    );
    const group = screen.getByRole("group", {
      name: "Update this application",
    });
    expect(group).toBeVisible();
    expect(group).toHaveAttribute("data-testid", "reactivation-actions");
    expect(within(group).getByText(/went quiet/)).toBeInTheDocument();
    expect(names()).toEqual([
      "I submitted my application",
      "I have an interview",
      "I received an offer",
      "I was rejected",
      "Withdraw",
    ]);
  });

  it.each<ApplicationStatus>([
    "Hired",
    "Rejected",
    "Withdrawn",
    "Declined_By_Candidate",
  ])("shows no action for the terminal status %s", (status) => {
    const { container } = renderWithProviders(
      <ApplicationStatusActions application={candidateApplication(status)} />,
    );
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    expect(container).toBeEmptyDOMElement();
  });

  it("reports the chosen status with one click and no confirmation step", async () => {
    api.reportOwnStatus.mockResolvedValue(candidateApplication("Submitted"));
    renderWithProviders(
      <ApplicationStatusActions application={candidateApplication("Stale")} />,
    );

    fireEvent.click(
      screen.getByRole("button", { name: "I submitted my application" }),
    );

    await waitFor(() =>
      expect(api.reportOwnStatus).toHaveBeenCalledExactlyOnceWith(
        "app-1",
        "Submitted",
      ),
    );
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("shows a localized message and refreshes the status on a 409", async () => {
    api.reportOwnStatus.mockRejectedValue(
      apiError(409, "transition_not_permitted", { current_status: "Offer" }),
    );
    const { queryClient } = renderWithProviders(
      <ApplicationStatusActions
        application={candidateApplication("Submitted")}
      />,
    );
    const invalidate = vi.spyOn(queryClient, "invalidateQueries");

    fireEvent.click(
      screen.getByRole("button", { name: "I have an interview" }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This status change is no longer possible. The application was refreshed.",
    );
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: CANDIDATE_APPLICATIONS_QUERY_KEY,
    });
  });

  it("shows a localized message for an unavailable service", async () => {
    api.reportOwnStatus.mockRejectedValue(
      apiError(503, "dependency_unavailable"),
    );
    renderWithProviders(
      <ApplicationStatusActions
        application={candidateApplication("Interested")}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A service is temporarily unavailable. Try again shortly.",
    );
  });
});
