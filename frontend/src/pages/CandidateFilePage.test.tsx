import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as fileApi from "@/lib/candidateFile/candidateFileApi";
import type {
  CandidateFileSelf,
  DeletionRequestSelf,
} from "@/lib/candidateFile/candidateFileApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import CandidateFilePage from "./CandidateFilePage";

vi.mock("@/lib/candidateFile/candidateFileApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/candidateFile/candidateFileApi")
  >()),
  fetchOwnFile: vi.fn(),
  requestDeletion: vi.fn(),
  cancelDeletion: vi.fn(),
}));
const api = vi.mocked(fileApi);

function file(deletion: DeletionRequestSelf | null = null): CandidateFileSelf {
  return {
    profile: {
      id: "r1",
      full_name: "Dana Levi",
      contact_email: "dana@example.com",
      phone_number: "+972500000000",
      location: "Haifa",
      years_experience: 3,
      lifecycle_state: "Under_Review",
      decline_message: null,
      created_at: "2026-11-01T10:00:00Z",
      updated_at: "2026-11-01T10:00:00Z",
    },
    cv: null,
    timeline: [
      {
        event_type: "registered",
        from_state: null,
        to_state: "Registered",
        created_at: "2026-11-01T10:00:00Z",
      },
    ],
    deletion_request: deletion,
  };
}

const REQUESTED: DeletionRequestSelf = {
  status: "Requested",
  requested_at: "2026-11-02T10:00:00Z",
  updated_at: "2026-11-02T10:00:00Z",
};

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("CandidateFilePage", () => {
  it("shows the own file with no notes, audit log or admin control", async () => {
    api.fetchOwnFile.mockResolvedValue(file());
    renderWithProviders(<CandidateFilePage />);
    expect(await screen.findByText("Dana Levi")).toBeInTheDocument();
    expect(screen.getByText("Registered", { selector: "span" })).toBeVisible();
    expect(screen.queryByText("Admin notes")).toBeNull();
    expect(screen.queryByText("Access log")).toBeNull();
    expect(screen.queryByTestId("admin-note")).toBeNull();
    expect(
      screen.queryByRole("button", { name: "Fulfil and erase" }),
    ).toBeNull();
  });

  it("sends a deletion request only after the explicit confirmation", async () => {
    api.fetchOwnFile.mockResolvedValue(file());
    api.requestDeletion.mockResolvedValue(REQUESTED);
    renderWithProviders(<CandidateFilePage />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Ask HasoubLabs to delete my data",
      }),
    );
    expect(
      screen.getByText(/This asks HasoubLabs to erase your data/),
    ).toBeInTheDocument();
    const confirm = screen.getByRole("button", {
      name: "Send the deletion request",
    });
    expect(confirm).toBeDisabled();
    fireEvent.click(confirm);
    expect(api.requestDeletion).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("checkbox"));
    await waitFor(() => expect(confirm).toBeEnabled());
    fireEvent.click(confirm);
    await waitFor(() => expect(api.requestDeletion).toHaveBeenCalledTimes(1));
  });

  it("shows the status and a cancel action while Requested", async () => {
    api.fetchOwnFile.mockResolvedValue(file(REQUESTED));
    api.cancelDeletion.mockResolvedValue({ ...REQUESTED, status: "Cancelled" });
    renderWithProviders(<CandidateFilePage />);
    expect(await screen.findByTestId("deletion-status")).toHaveTextContent(
      "Your deletion request: Requested",
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel my request" }));
    await waitFor(() => expect(api.cancelDeletion).toHaveBeenCalledTimes(1));
  });

  it("renders in Arabic with a right-to-left document", async () => {
    api.fetchOwnFile.mockResolvedValue(file(REQUESTED));
    renderWithProviders(<CandidateFilePage />);
    await act(() => i18n.changeLanguage("ar"));
    expect(await screen.findByText("ملفك")).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
    expect(screen.getByRole("button", { name: "ألغِ طلبي" })).toBeVisible();
  });
});
