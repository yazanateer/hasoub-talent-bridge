import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as referralsApi from "@/lib/referrals/referralsApi";
import type { ReferralStatus } from "@/lib/referrals/schemas";
import { apiError } from "@/test/applicationFixtures";
import { referrerReferral } from "@/test/referralFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

import ReferrerReferralRequestDetailPage from "./ReferrerReferralRequestDetailPage";
import ReferrerReferralRequestsPage from "./ReferrerReferralRequestsPage";

vi.mock("@/lib/referrals/referralsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/referrals/referralsApi")>()),
  fetchReferrerReferralRequests: vi.fn(),
  fetchReferrerReferralRequest: vi.fn(),
  respondToReferralRequest: vi.fn(),
}));
const api = vi.mocked(referralsApi);

afterEach(() => vi.resetAllMocks());

function renderDetail() {
  return renderWithProviders(
    <Routes>
      <Route
        path="/referrer/referral-requests/:requestId"
        element={<ReferrerReferralRequestDetailPage />}
      />
    </Routes>,
    "/referrer/referral-requests/ref-1",
  );
}

describe("ReferrerReferralRequestDetailPage (12.9, 12.10, 12.13)", () => {
  it.each<ReferralStatus>(["Referred", "Declined"])(
    "shows no response control when %s",
    async (status) => {
      api.fetchReferrerReferralRequest.mockResolvedValue(
        referrerReferral(status),
      );
      renderDetail();
      expect(await screen.findByTestId("referral-status")).toHaveTextContent(
        status,
      );
      expect(screen.queryByTestId("mark-referred")).not.toBeInTheDocument();
      expect(screen.queryByTestId("referrer-decline")).not.toBeInTheDocument();
    },
  );

  it("shows only the full name, the job and the status", async () => {
    api.fetchReferrerReferralRequest.mockResolvedValue(referrerReferral());
    const { container } = renderDetail();
    expect(await screen.findByTestId("candidate-name")).toHaveTextContent(
      "Dana Haddad",
    );
    expect(screen.getAllByText("Backend Engineer").length).toBeGreaterThan(0);
    expect(screen.getByText("Acme")).toBeInTheDocument();
    expect(container.textContent).not.toMatch(/@|CV|score|profile/i);
    expect(screen.getByRole("link", { name: "Message HL" })).toHaveAttribute(
      "href",
      "/referrer/threads",
    );
  });

  it("marks as referred only after confirm, disabled while in flight", async () => {
    api.fetchReferrerReferralRequest.mockResolvedValue(referrerReferral());
    api.respondToReferralRequest.mockReturnValue(new Promise(() => {}));
    renderDetail();
    fireEvent.click(await screen.findByTestId("mark-referred"));
    const dialog = await screen.findByRole("alertdialog");
    expect(api.respondToReferralRequest).not.toHaveBeenCalled();
    fireEvent.click(
      within(dialog).getByRole("button", { name: "Mark as referred" }),
    );
    await waitFor(() =>
      expect(api.respondToReferralRequest).toHaveBeenCalledWith(
        "ref-1",
        "Referred",
      ),
    );
    expect(
      await screen.findByRole("button", { name: "Saving..." }),
    ).toBeDisabled();
    expect(screen.getByTestId("referrer-decline")).toBeDisabled();
  });

  it("declines after confirm and then shows the request read-only", async () => {
    api.fetchReferrerReferralRequest
      .mockResolvedValueOnce(referrerReferral())
      .mockResolvedValue(referrerReferral("Declined"));
    api.respondToReferralRequest.mockResolvedValue(
      referrerReferral("Declined"),
    );
    renderDetail();
    fireEvent.click(await screen.findByTestId("referrer-decline"));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Decline request",
      }),
    );
    await waitFor(() =>
      expect(api.respondToReferralRequest).toHaveBeenCalledWith(
        "ref-1",
        "Declined",
      ),
    );
    await waitFor(() =>
      expect(screen.queryByTestId("mark-referred")).not.toBeInTheDocument(),
    );
  });

  it("on a conflict says why and reloads", async () => {
    api.fetchReferrerReferralRequest
      .mockResolvedValueOnce(referrerReferral())
      .mockResolvedValue(referrerReferral("Declined"));
    api.respondToReferralRequest.mockRejectedValue(
      apiError(409, "transition_not_permitted"),
    );
    renderDetail();
    fireEvent.click(await screen.findByTestId("mark-referred"));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Mark as referred",
      }),
    );
    await waitFor(() =>
      expect(screen.getByTestId("referral-status")).toHaveTextContent(
        "Declined",
      ),
    );
  });

  it("shows the placeholders when details are unavailable", async () => {
    api.fetchReferrerReferralRequest.mockResolvedValue(
      referrerReferral("Sent_To_Referrer", {
        candidate_full_name: null,
        candidate_details_available: false,
        job_title: null,
        job_company_name: null,
        job_details_available: false,
      }),
    );
    renderDetail();
    expect(await screen.findAllByTestId("details-unavailable")).toHaveLength(3);
    expect(screen.getByTestId("mark-referred")).toBeEnabled();
  });

  it("shows an error state", async () => {
    api.fetchReferrerReferralRequest.mockRejectedValue(
      apiError(404, "not_found"),
    );
    renderDetail();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This referral request was not found.",
    );
  });
});

describe("ReferrerReferralRequestsPage (12.9, 12.12)", () => {
  it("shows loading, then the forwarded requests in server order", async () => {
    api.fetchReferrerReferralRequests.mockResolvedValue({
      items: [
        referrerReferral("Sent_To_Referrer", {
          id: "ref-2",
          candidate_full_name: "سارة خليل",
        }),
        referrerReferral("Referred"),
      ],
      next_cursor: null,
      total_count: 2,
    });
    renderWithProviders(<ReferrerReferralRequestsPage />);
    expect(screen.getByRole("status")).toBeInTheDocument();
    const cards = await screen.findAllByTestId("referrer-referral-card");
    expect(cards).toHaveLength(2);
    expect(within(cards[0]!).getByText("سارة خليل")).toHaveAttribute(
      "dir",
      "auto",
    );
    expect(within(cards[1]!).getByTestId("referral-status")).toHaveTextContent(
      "Referred",
    );
  });

  it("shows the empty state", async () => {
    api.fetchReferrerReferralRequests.mockResolvedValue({
      items: [],
      next_cursor: null,
      total_count: 0,
    });
    renderWithProviders(<ReferrerReferralRequestsPage />);
    expect(
      await screen.findByText(
        "No referral requests have been sent to you yet.",
      ),
    ).toBeInTheDocument();
  });

  it("shows the error state with a working retry", async () => {
    api.fetchReferrerReferralRequests
      .mockRejectedValueOnce(apiError(503, "dependency_unavailable"))
      .mockResolvedValue({ items: [], next_cursor: null, total_count: 0 });
    renderWithProviders(<ReferrerReferralRequestsPage />);
    fireEvent.click(
      within(await screen.findByRole("alert")).getByRole("button", {
        name: "Try again",
      }),
    );
    expect(
      await screen.findByText(
        "No referral requests have been sent to you yet.",
      ),
    ).toBeInTheDocument();
  });
});
