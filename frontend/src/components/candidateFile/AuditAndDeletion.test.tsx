import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { AxiosError, type AxiosResponse } from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as fileApi from "@/lib/candidateFile/candidateFileApi";
import type { DeletionRequestAdmin } from "@/lib/candidateFile/candidateFileApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import { AuditLogTable } from "./AuditLogTable";
import { DeletionRequestsTable } from "./DeletionRequestsTable";

vi.mock("@/lib/candidateFile/candidateFileApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/candidateFile/candidateFileApi")
  >()),
  fetchAuditLog: vi.fn(),
  fulfilDeletion: vi.fn(),
  retryDeletion: vi.fn(),
  fetchDeletionRequests: vi.fn(),
}));
const api = vi.mocked(fileApi);

function request(
  id: string,
  status: DeletionRequestAdmin["status"],
): DeletionRequestAdmin {
  return {
    id,
    record_id: `record-${id}`,
    status,
    requested_at: "2026-11-01T10:00:00Z",
    updated_at: "2026-11-01T10:00:00Z",
    fulfilled_by: null,
    completed_at: null,
    last_error_code: null,
  };
}

function AuditTab() {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button type="button" onClick={() => setOpen(true)}>
        open
      </button>
      <AuditLogTable recordId="r1" enabled={open} />
    </>
  );
}

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("AuditLogTable", () => {
  it("is not fetched until enabled, then pages with load more", async () => {
    const entry = (admin: string) => ({
      admin_identifier: admin,
      record_id: "r1",
      view_type: "file" as const,
      cv_version_id: null,
      viewed_at: "2026-11-01T10:00:00Z",
    });
    api.fetchAuditLog
      .mockResolvedValueOnce({ entries: [entry("a2")], next_cursor: "c1" })
      .mockResolvedValueOnce({ entries: [entry("a1")], next_cursor: null });
    renderWithProviders(<AuditTab />);
    expect(api.fetchAuditLog).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "open" }));
    expect(await screen.findAllByTestId("audit-entry")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await waitFor(() =>
      expect(screen.getAllByTestId("audit-entry")).toHaveLength(2),
    );
    expect(api.fetchAuditLog).toHaveBeenLastCalledWith("r1", "c1");
    expect(screen.queryByRole("button", { name: "Load more" })).toBeNull();
  });
});

describe("DeletionRequestsTable", () => {
  it("offers fulfil for Requested and retry for unfinished erasures", () => {
    renderWithProviders(
      <DeletionRequestsTable
        requests={[
          request("1", "Requested"),
          request("2", "Completed_Pending_Downstream"),
          request("3", "Completed"),
        ]}
      />,
    );
    expect(
      screen.getAllByRole("button", { name: "Fulfil and erase" }),
    ).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Retry" })).toHaveLength(1);
  });

  it("shows a localized conflict naming the status", async () => {
    api.fulfilDeletion.mockRejectedValue(
      new AxiosError("failed", "ERR", undefined, undefined, {
        status: 409,
        data: {
          error: {
            code: "deletion_not_fulfillable",
            message: "x",
            deletion_status: "Cancelled",
          },
        },
      } as AxiosResponse),
    );
    renderWithProviders(
      <DeletionRequestsTable requests={[request("1", "Requested")]} />,
    );
    await act(() => i18n.changeLanguage("he"));
    fireEvent.click(screen.getByRole("button", { name: "ביצוע ומחיקה" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "לא ניתן לבצע את הבקשה; הסטטוס שלה בוטלה.",
    );
  });
});
