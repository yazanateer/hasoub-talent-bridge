import { fireEvent, screen } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as fileApi from "@/lib/candidateFile/candidateFileApi";
import type { CandidateFileAdmin } from "@/lib/candidateFile/candidateFileApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import AdminCandidateFilePage from "./AdminCandidateFilePage";

vi.mock("@/lib/candidateFile/candidateFileApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/candidateFile/candidateFileApi")
  >()),
  fetchAdminFile: vi.fn(),
  fetchAuditLog: vi.fn(),
}));
vi.mock("@/lib/auth/useSession", () => ({
  useSession: () => ({
    session: { id: "admin-1", role: "HL_Admin" },
    isLoading: false,
  }),
}));
const api = vi.mocked(fileApi);

const FILE: CandidateFileAdmin = {
  record: {
    id: "r1",
    account_identifier: "acct-1",
    is_current: true,
    full_name: "Dana Levi",
    contact_email: "dana@example.com",
    phone_number: "+972500000000",
    location: "Haifa",
    years_experience: 3,
    lifecycle_state: "Under_Review",
    decline_message: null,
    declined_at: null,
    created_at: "2026-11-01T10:00:00Z",
    updated_at: "2026-11-01T10:00:00Z",
  },
  cv: {
    current_version_id: null,
    current_facts: null,
    current_facts_version_id: null,
    versions: [],
  },
  notes: [
    {
      id: "n1",
      record_id: "r1",
      tier: "Human_Only",
      body: "Private impression",
      author_identifier: "admin-1",
      created_at: "2026-11-01T10:00:00Z",
      updated_at: "2026-11-01T10:00:00Z",
    },
  ],
  timeline: [],
  deletion_request: {
    id: "d1",
    record_id: "r1",
    status: "Requested",
    requested_at: "2026-11-02T10:00:00Z",
    updated_at: "2026-11-02T10:00:00Z",
    fulfilled_by: null,
    completed_at: null,
    last_error_code: null,
  },
};

function renderPage() {
  return renderWithProviders(
    <Routes>
      <Route
        path="/admin/candidates/:recordId/file"
        element={<AdminCandidateFilePage />}
      />
    </Routes>,
    "/admin/candidates/r1/file",
  );
}

afterEach(() => vi.clearAllMocks());

describe("AdminCandidateFilePage", () => {
  it("shows the file sections, then notes and the access log on their tabs", async () => {
    api.fetchAdminFile.mockResolvedValue(FILE);
    api.fetchAuditLog.mockResolvedValue({ entries: [], next_cursor: null });
    renderPage();

    expect(
      await screen.findByRole("heading", { name: "Dana Levi" }),
    ).toBeVisible();
    expect(api.fetchAdminFile).toHaveBeenCalledWith("r1");
    expect(screen.getByText("Status: Requested")).toBeInTheDocument();
    expect(screen.getByText("No CV has been uploaded.")).toBeInTheDocument();
    expect(api.fetchAuditLog).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("tab", { name: "Notes" }));
    expect(screen.getByText("Private impression")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Access log" }));
    expect(await screen.findByText("No views recorded.")).toBeInTheDocument();
    expect(api.fetchAuditLog).toHaveBeenCalledWith("r1", null);
  });
});
