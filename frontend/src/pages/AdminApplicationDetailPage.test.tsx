import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as applicationsApi from "@/lib/applications/applicationsApi";
import { adminDetail, apiError } from "@/test/applicationFixtures";
import { renderWithProviders } from "@/test/renderWithProviders";

import AdminApplicationDetailPage from "./AdminApplicationDetailPage";

vi.mock("@/lib/applications/applicationsApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/applications/applicationsApi")
  >()),
  fetchAdminApplication: vi.fn(),
  fetchAdminApplications: vi.fn(),
  overrideApplicationStatus: vi.fn(),
}));
const api = vi.mocked(applicationsApi);

function renderPage() {
  return renderWithProviders(
    <Routes>
      <Route
        path="/admin/applications/:applicationId"
        element={<AdminApplicationDetailPage />}
      />
    </Routes>,
    "/admin/applications/app-1",
  );
}

afterEach(() => vi.resetAllMocks());

describe("AdminApplicationDetailPage", () => {
  it("shows the timeline with actor kind and the override marker", async () => {
    api.fetchAdminApplication.mockResolvedValue(adminDetail());
    renderPage();

    expect(
      await screen.findByRole("table", { name: "Timeline" }),
    ).toBeInTheDocument();
    expect(api.fetchAdminApplication).toHaveBeenCalledWith("app-1");
    const rows = screen.getAllByTestId("timeline-entry");
    expect(rows).toHaveLength(2);
    expect(within(rows[0]!).getByText("Candidate")).toBeInTheDocument();
    expect(within(rows[0]!).queryByTestId("override-marker")).toBeNull();
    expect(within(rows[1]!).getByText("HL Admin")).toBeInTheDocument();
    expect(within(rows[1]!).getByTestId("override-marker")).toHaveTextContent(
      "Override",
    );
  });

  it("shows the application's fields, job and candidate", async () => {
    api.fetchAdminApplication.mockResolvedValue(
      adminDetail({ needs_attention: true, placement_status: "Conflict" }),
    );
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "Application" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Dana Haddad")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Candidate file" }),
    ).toHaveAttribute("href", "/admin/candidates/rec-1/file");
    expect(screen.getByText("Backend Engineer")).toBeInTheDocument();
    expect(screen.getByTestId("needs-attention")).toBeInTheDocument();
    expect(screen.getByTestId("placement-status")).toHaveTextContent(
      "Could not mark the candidate Placed",
    );
    expect(
      screen.getByText("22222222-2222-4222-8222-222222222222", {
        selector: "dd",
      }),
    ).toHaveAttribute("dir", "ltr");
    expect(
      screen.getByRole("link", { name: "All applications" }),
    ).toHaveAttribute("href", "/admin/applications");
  });

  it("overrides after confirmation and shows the new status and timeline", async () => {
    api.fetchAdminApplication.mockResolvedValue(adminDetail());
    api.fetchAdminApplications.mockResolvedValue({
      items: [],
      next_cursor: null,
      active_count: 0,
    });
    const base = adminDetail();
    api.overrideApplicationStatus.mockResolvedValue(
      adminDetail({
        status: "Hired",
        placement_status: "Pending",
        timeline: [
          ...base.timeline,
          {
            from_status: "Submitted",
            to_status: "Hired",
            actor_id: "33333333-3333-4333-8333-333333333333",
            actor_kind: "HL_Admin",
            is_override: true,
            created_at: "2026-11-03T08:00:00Z",
          },
        ],
      }),
    );
    renderPage();
    await screen.findByRole("table", { name: "Timeline" });

    fireEvent.change(screen.getByLabelText("New status"), {
      target: { value: "Hired" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Override status" }));
    expect(api.overrideApplicationStatus).not.toHaveBeenCalled();
    fireEvent.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Override",
      }),
    );

    await waitFor(() =>
      expect(screen.getAllByTestId("timeline-entry")).toHaveLength(3),
    );
    expect(api.overrideApplicationStatus).toHaveBeenCalledWith(
      "app-1",
      "Hired",
    );
    expect(screen.getAllByTestId("application-status")[0]).toHaveTextContent(
      "Hired",
    );
    expect(screen.getByTestId("placement-status")).toHaveTextContent("Pending");
  });

  it("shows a localized error for an unknown application", async () => {
    api.fetchAdminApplication.mockRejectedValue(apiError(404, "not_found"));
    renderPage();
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This application was not found.",
    );
    expect(
      screen.getByRole("link", { name: "All applications" }),
    ).toBeInTheDocument();
  });
});
