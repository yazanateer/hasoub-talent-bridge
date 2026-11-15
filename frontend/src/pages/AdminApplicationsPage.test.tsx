import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import { adminDetail, adminItem, apiError } from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

import AdminApplicationsPage from "./AdminApplicationsPage";

vi.mock("@/lib/applications/applicationsApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/applications/applicationsApi")
  >()),
  fetchAdminApplications: vi.fn(),
  overrideApplicationStatus: vi.fn(),
}));
const api = vi.mocked(applicationsApi);

const JOB_ID = "11111111-1111-4111-8111-111111111111";

function page(items = [adminItem()], activeCount = 1) {
  return { items, next_cursor: null, active_count: activeCount };
}

afterEach(() => vi.resetAllMocks());

describe("AdminApplicationsPage", () => {
  it("lists applications with the candidate name, a file link and the active count", async () => {
    api.fetchAdminApplications.mockResolvedValue(
      page(
        [
          adminItem({ needs_attention: true }),
          adminItem({ id: "app-2", status: "Stale" }),
        ],
        1,
      ),
    );
    renderWithProviders(<AdminApplicationsPage />);

    const rows = await screen.findAllByTestId("admin-application-row");
    expect(rows).toHaveLength(2);
    const first = within(rows[0]!);
    expect(first.getByText("Dana Haddad")).toHaveAttribute("dir", "auto");
    expect(first.getByRole("link", { name: "Candidate file" })).toHaveAttribute(
      "href",
      "/admin/candidates/rec-1/file",
    );
    expect(first.getByText("Backend Engineer")).toBeInTheDocument();
    expect(first.getByText("Acme")).toBeInTheDocument();
    expect(first.getByTestId("application-status")).toHaveTextContent(
      "Submitted",
    );
    expect(first.getByTestId("needs-attention")).toHaveTextContent(
      "Needs attention",
    );
    expect(first.getByRole("link", { name: "Open" })).toHaveAttribute(
      "href",
      "/admin/applications/app-1",
    );
    // Stale stays visible to an admin.
    expect(
      within(rows[1]!).getByTestId("application-status"),
    ).toHaveTextContent("Stale");
    expect(within(rows[1]!).queryByTestId("needs-attention")).toBeNull();
    expect(screen.getByTestId("active-count")).toHaveTextContent(
      "Active applications: 1",
    );
    expect(api.fetchAdminApplications).toHaveBeenCalledWith({}, null);
  });

  it("calls the API with the status, job and needs-attention filters", async () => {
    api.fetchAdminApplications.mockResolvedValue(page());
    renderWithProviders(<AdminApplicationsPage />);
    await screen.findAllByTestId("admin-application-row");

    fireEvent.change(screen.getByLabelText("Status"), {
      target: { value: "Stale" },
    });
    await waitFor(() =>
      expect(api.fetchAdminApplications).toHaveBeenLastCalledWith(
        { status: "Stale" },
        null,
      ),
    );

    fireEvent.click(screen.getByLabelText("Needs attention only"));
    await waitFor(() =>
      expect(api.fetchAdminApplications).toHaveBeenLastCalledWith(
        { status: "Stale", needs_attention: true },
        null,
      ),
    );

    const jobInput = screen.getByLabelText("Job ID");
    expect(jobInput).toHaveAttribute("dir", "ltr");
    // An incomplete id is not sent.
    fireEvent.change(jobInput, { target: { value: "1111" } });
    fireEvent.change(jobInput, { target: { value: `  ${JOB_ID} ` } });
    await waitFor(() =>
      expect(api.fetchAdminApplications).toHaveBeenLastCalledWith(
        { status: "Stale", job_id: JOB_ID, needs_attention: true },
        null,
      ),
    );
    for (const [filters] of api.fetchAdminApplications.mock.calls) {
      expect(filters.job_id === undefined || filters.job_id === JOB_ID).toBe(
        true,
      );
    }

    fireEvent.change(screen.getByLabelText("Status"), {
      target: { value: "" },
    });
    await waitFor(() =>
      expect(api.fetchAdminApplications).toHaveBeenLastCalledWith(
        { job_id: JOB_ID, needs_attention: true },
        null,
      ),
    );
  });

  it("requires the confirmation step before an override is sent", async () => {
    api.fetchAdminApplications.mockResolvedValue(page());
    api.overrideApplicationStatus.mockResolvedValue(
      adminDetail({ status: "Hired", placement_status: "Pending" }),
    );
    renderWithProviders(<AdminApplicationsPage />);
    await screen.findAllByTestId("admin-application-row");

    const overrideButton = screen.getByRole("button", {
      name: "Override status",
    });
    expect(overrideButton).toBeDisabled(); // nothing chosen yet
    const select = screen.getByLabelText("New status");
    // Every status but the current one and Stale is offered.
    expect(
      within(select)
        .getAllByRole("option")
        .map((option) => option.getAttribute("value")),
    ).toEqual([
      "",
      "Interested",
      "Interviewing",
      "Offer",
      "Hired",
      "Rejected",
      "Withdrawn",
      "Declined_By_Candidate",
    ]);

    fireEvent.change(select, { target: { value: "Hired" } });
    fireEvent.click(overrideButton);

    const dialog = screen.getByRole("alertdialog", {
      name: "Override this application's status?",
    });
    expect(dialog).toHaveTextContent("from Submitted to Hired");
    expect(api.overrideApplicationStatus).not.toHaveBeenCalled();

    // Cancelling sends nothing.
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(api.overrideApplicationStatus).not.toHaveBeenCalled();

    fireEvent.click(overrideButton);
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Override",
      }),
    );

    await waitFor(() =>
      expect(api.overrideApplicationStatus).toHaveBeenCalledExactlyOnceWith(
        "app-1",
        "Hired",
      ),
    );
    await waitFor(() =>
      expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument(),
    );
    // The list is refreshed afterwards.
    await waitFor(() =>
      expect(api.fetchAdminApplications.mock.calls.length).toBeGreaterThan(1),
    );
  });

  it("shows a localized message when the override is rejected", async () => {
    api.fetchAdminApplications.mockResolvedValue(page());
    api.overrideApplicationStatus.mockRejectedValue(apiError(404, "not_found"));
    renderWithProviders(<AdminApplicationsPage />);
    await screen.findAllByTestId("admin-application-row");

    fireEvent.change(screen.getByLabelText("New status"), {
      target: { value: "Rejected" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Override status" }));
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Override",
      }),
    );

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This application was not found.",
    );
  });

  it("degrades when candidate or job details are unavailable", async () => {
    api.fetchAdminApplications.mockResolvedValue(
      page([
        adminItem({
          candidate: null,
          candidate_details_available: false,
          job: null,
          job_details_available: false,
        }),
      ]),
    );
    renderWithProviders(<AdminApplicationsPage />);

    const row = within(
      (await screen.findAllByTestId("admin-application-row"))[0]!,
    );
    expect(
      row.getByText("Candidate details are temporarily unavailable."),
    ).toBeInTheDocument();
    expect(row.queryByRole("link", { name: "Candidate file" })).toBeNull();
    // The account id still identifies the application, left to right.
    expect(
      row.getByText("22222222-2222-4222-8222-222222222222"),
    ).toHaveAttribute("dir", "ltr");
    expect(
      row.getByText("Job details are temporarily unavailable."),
    ).toBeInTheDocument();
    expect(row.getByTestId("application-status")).toBeInTheDocument();
  });

  it("shows the empty state and a load error", async () => {
    api.fetchAdminApplications.mockResolvedValueOnce(page([], 0));
    const first = renderWithProviders(<AdminApplicationsPage />);
    expect(
      await screen.findByText("No applications match these filters."),
    ).toBeInTheDocument();
    expect(screen.getByTestId("active-count")).toHaveTextContent("0");
    first.unmount();

    api.fetchAdminApplications.mockRejectedValueOnce(
      apiError(503, "dependency_unavailable"),
    );
    renderWithProviders(<AdminApplicationsPage />);
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "A service is temporarily unavailable. Try again shortly.",
    );
  });

  it("shows no score or band", async () => {
    api.fetchAdminApplications.mockResolvedValue(page());
    const { container } = renderWithProviders(<AdminApplicationsPage />);
    await screen.findAllByTestId("admin-application-row");
    expect(container.textContent).not.toMatch(/score|recommended|stretch/i);
  });
});
