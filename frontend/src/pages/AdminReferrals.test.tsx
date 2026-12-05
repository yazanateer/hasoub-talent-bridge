import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as referralsApi from "@/lib/referrals/referralsApi";
import type { ReferralStatus } from "@/lib/referrals/schemas";
import { apiError } from "@/test/applicationFixtures";
import {
  adminReferralDetail,
  adminReferralItem,
} from "@/test/referralFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

import AdminReferralRequestDetailPage from "./AdminReferralRequestDetailPage";
import AdminReferralRequestsPage from "./AdminReferralRequestsPage";

vi.mock("@/lib/referrals/referralsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/referrals/referralsApi")>()),
  fetchAdminReferralRequests: vi.fn(),
  fetchAdminReferralRequest: vi.fn(),
  forwardReferralRequest: vi.fn(),
  declineReferralRequest: vi.fn(),
}));
const api = vi.mocked(referralsApi);
const JOB_ID = "11111111-1111-4111-8111-111111111111";
const CANDIDATE_ID = "22222222-2222-4222-8222-222222222222";

afterEach(() => vi.resetAllMocks());

function page(items = [adminReferralItem()], extra = {}) {
  return {
    items,
    next_cursor: null,
    total_count: items.length,
    requested_count: items.filter((i) => i.status === "Requested").length,
    ...extra,
  };
}

function renderDetail() {
  return renderWithProviders(
    <Routes>
      <Route
        path="/admin/referral-requests/:requestId"
        element={<AdminReferralRequestDetailPage />}
      />
    </Routes>,
    "/admin/referral-requests/ref-1",
  );
}

describe("AdminReferralRequestsPage (12.7, 12.12)", () => {
  it("shows the counts and the rows", async () => {
    api.fetchAdminReferralRequests.mockResolvedValue(
      page([
        adminReferralItem(),
        adminReferralItem("Declined", { id: "ref-2" }),
      ]),
    );
    renderWithProviders(<AdminReferralRequestsPage />);
    expect(await screen.findAllByTestId("admin-referral-row")).toHaveLength(2);
    expect(screen.getByTestId("requested-count")).toHaveTextContent(
      "Waiting for review: 1",
    );
    expect(screen.getByTestId("total-count")).toHaveTextContent(
      "Matching requests: 2",
    );
    expect(api.fetchAdminReferralRequests).toHaveBeenCalledWith({}, null);
  });

  it("builds the filter query from every control", async () => {
    api.fetchAdminReferralRequests.mockResolvedValue(page());
    renderWithProviders(<AdminReferralRequestsPage />);
    await screen.findAllByTestId("admin-referral-row");

    fireEvent.change(screen.getByTestId("filter-status"), {
      target: { value: "Sent_To_Referrer" },
    });
    fireEvent.change(screen.getByTestId("filter-job"), {
      target: { value: JOB_ID },
    });
    fireEvent.change(screen.getByTestId("filter-candidate"), {
      target: { value: CANDIDATE_ID },
    });
    fireEvent.change(screen.getByTestId("filter-from"), {
      target: { value: "2026-11-01" },
    });
    fireEvent.change(screen.getByTestId("filter-to"), {
      target: { value: "2026-11-30" },
    });

    await waitFor(() => {
      const [filters, cursor] = api.fetchAdminReferralRequests.mock.lastCall!;
      expect(filters).toMatchObject({
        status: "Sent_To_Referrer",
        job_id: JOB_ID,
        candidate_account_id: CANDIDATE_ID,
      });
      expect(new Date(filters.created_from!).getTime()).toBeLessThan(
        new Date(filters.created_to!).getTime(),
      );
      expect(cursor).toBeNull();
    });
  });

  it("does not send an incomplete id", async () => {
    api.fetchAdminReferralRequests.mockResolvedValue(page());
    renderWithProviders(<AdminReferralRequestsPage />);
    await screen.findAllByTestId("admin-referral-row");
    fireEvent.change(screen.getByTestId("filter-job"), {
      target: { value: "1111" },
    });
    await waitFor(() =>
      expect(api.fetchAdminReferralRequests.mock.lastCall![0]).toEqual({}),
    );
  });

  it("moves between pages with the cursor", async () => {
    api.fetchAdminReferralRequests
      .mockResolvedValueOnce(page([adminReferralItem()], { next_cursor: "c2" }))
      .mockResolvedValue(
        page([adminReferralItem("Declined", { id: "ref-2" })]),
      );
    renderWithProviders(<AdminReferralRequestsPage />);
    await screen.findAllByTestId("admin-referral-row");
    expect(screen.getByTestId("page-previous")).toBeDisabled();
    fireEvent.click(screen.getByTestId("page-next"));
    await waitFor(() =>
      expect(api.fetchAdminReferralRequests).toHaveBeenLastCalledWith({}, "c2"),
    );
    await waitFor(() =>
      expect(screen.getByTestId("page-previous")).toBeEnabled(),
    );
  });

  it("offers to clear the filters on a filtered empty list", async () => {
    api.fetchAdminReferralRequests.mockResolvedValue(page([]));
    renderWithProviders(<AdminReferralRequestsPage />);
    expect(
      await screen.findByText("There are no referral requests."),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByTestId("filter-status"), {
      target: { value: "Referred" },
    });
    const clear = await screen.findByRole("button", { name: "Clear filters" });
    expect(
      screen.getByText("No referral requests match these filters."),
    ).toBeInTheDocument();
    fireEvent.click(clear);
    await waitFor(() =>
      expect(api.fetchAdminReferralRequests.mock.lastCall![0]).toEqual({}),
    );
  });

  it("shows loading, then an error state with a working retry", async () => {
    api.fetchAdminReferralRequests
      .mockRejectedValueOnce(apiError(500, "internal_error"))
      .mockResolvedValue(page());
    renderWithProviders(<AdminReferralRequestsPage />);
    expect(screen.getByRole("status")).toBeInTheDocument();
    const alert = await screen.findByRole("alert");
    fireEvent.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findAllByTestId("admin-referral-row")).toHaveLength(1);
  });

  it("marks unavailable job and candidate details separately", async () => {
    api.fetchAdminReferralRequests.mockResolvedValue(
      page([
        adminReferralItem("Requested", {
          job_title: null,
          job_company_name: null,
          job_details_available: false,
        }),
      ]),
    );
    renderWithProviders(<AdminReferralRequestsPage />);
    const row = (await screen.findAllByTestId("admin-referral-row"))[0]!;
    expect(within(row).getAllByTestId("details-unavailable")).toHaveLength(1);
    expect(within(row).getByText("Dana Haddad")).toBeInTheDocument();
  });
});

describe("AdminReferralRequestDetailPage (12.8, 12.13, 12.14)", () => {
  it.each<[ReferralStatus, boolean, boolean]>([
    ["Requested", true, true],
    ["Sent_To_Referrer", false, true],
    ["Referred", false, false],
    ["Declined", false, false],
  ])(
    "for %s: forward enabled %s, decline enabled %s",
    async (status, forward, decline) => {
      api.fetchAdminReferralRequest.mockResolvedValue(
        adminReferralDetail(status),
      );
      renderDetail();
      const forwardButton = await screen.findByTestId("forward-referral");
      expect(forwardButton.hasAttribute("disabled")).toBe(!forward);
      expect(
        screen.getByTestId("decline-referral").hasAttribute("disabled"),
      ).toBe(!decline);
    },
  );

  it("shows candidate and job context and the full history", async () => {
    api.fetchAdminReferralRequest.mockResolvedValue(adminReferralDetail());
    renderDetail();
    expect(await screen.findByTestId("candidate-name")).toHaveTextContent(
      "Dana Haddad",
    );
    expect(screen.getByTestId("job-title")).toHaveTextContent(
      "Backend Engineer",
    );
    const [entry] = screen.getAllByTestId("referral-history-entry");
    expect(entry).toHaveTextContent("Created");
    expect(entry).toHaveTextContent(CANDIDATE_ID);
  });

  it("forwards only after confirm and disables the controls in flight", async () => {
    api.fetchAdminReferralRequest.mockResolvedValue(adminReferralDetail());
    api.forwardReferralRequest.mockReturnValue(new Promise(() => {}));
    renderDetail();
    fireEvent.click(await screen.findByTestId("forward-referral"));
    const dialog = await screen.findByRole("alertdialog");
    expect(api.forwardReferralRequest).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole("button", { name: "Forward" }));
    await waitFor(() =>
      expect(api.forwardReferralRequest).toHaveBeenCalledWith("ref-1"),
    );
    expect(
      await screen.findByRole("button", { name: "Forwarding..." }),
    ).toBeDisabled();
    expect(screen.getByTestId("decline-referral")).toBeDisabled();
  });

  it("declines after confirm", async () => {
    api.fetchAdminReferralRequest
      .mockResolvedValueOnce(adminReferralDetail("Sent_To_Referrer"))
      .mockResolvedValue(adminReferralDetail("Declined"));
    api.declineReferralRequest.mockResolvedValue(
      adminReferralDetail("Declined"),
    );
    renderDetail();
    fireEvent.click(await screen.findByTestId("decline-referral"));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Decline request",
      }),
    );
    await waitFor(() =>
      expect(screen.getByTestId("referral-status")).toHaveTextContent(
        "Declined",
      ),
    );
  });

  it("on a conflict closes the step, says why and reloads the request", async () => {
    api.fetchAdminReferralRequest
      .mockResolvedValueOnce(adminReferralDetail())
      .mockResolvedValue(adminReferralDetail("Declined"));
    api.forwardReferralRequest.mockRejectedValue(
      apiError(409, "transition_not_permitted", { current_status: "Declined" }),
    );
    renderDetail();
    fireEvent.click(await screen.findByTestId("forward-referral"));
    fireEvent.click(
      within(await screen.findByRole("alertdialog")).getByRole("button", {
        name: "Forward",
      }),
    );
    expect(
      await screen.findByText(
        "This request has already moved on. Its current status is shown.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByTestId("referral-status")).toHaveTextContent(
        "Declined",
      ),
    );
  });

  it("shows the placeholder for unavailable candidate details only", async () => {
    api.fetchAdminReferralRequest.mockResolvedValue(
      adminReferralDetail("Requested", {
        candidate_full_name: null,
        candidate_lifecycle_state: null,
        candidate_record_id: null,
        candidate_details_available: false,
      }),
    );
    renderDetail();
    expect(
      within(await screen.findByTestId("candidate-name")).getByTestId(
        "details-unavailable",
      ),
    ).toBeInTheDocument();
    expect(screen.getByTestId("job-title")).toHaveTextContent(
      "Backend Engineer",
    );
    expect(screen.getByTestId("forward-referral")).toBeEnabled();
  });

  it("shows an error state when the request cannot be loaded", async () => {
    api.fetchAdminReferralRequest.mockRejectedValue(apiError(404, "not_found"));
    renderDetail();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This referral request was not found.",
    );
  });
});
