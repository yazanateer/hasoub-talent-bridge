import { fireEvent, screen, waitFor } from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AdminCandidateThreadsPanel } from "@/components/threads/AdminCandidateThreadsPanel";
import i18n from "@/i18n";
import { api } from "@/lib/api";
import AdminCandidateThreadPage from "@/pages/AdminCandidateThreadPage";
import { renderWithProviders } from "@/test/renderWithProviders";

const SUMMARY = {
  id: "t1",
  subject: "Follow-up",
  created_at: "2026-11-19T10:00:00Z",
  last_message_at: "2026-11-19T10:00:00Z",
  message_count: 1,
  candidate_record_id: "r1",
};
const MESSAGE = {
  id: "m1",
  position: 1,
  author_label: "HL",
  author_account_id: "admin-7",
  body: "Hi there",
  created_at: "2026-11-19T10:00:00Z",
};

function httpError(status: number, code: string): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError("x", "ERR", { headers }, null, {
    status,
    statusText: "",
    headers,
    config: { headers },
    data: { error: { code, message: "x" } },
  });
}

function renderThread() {
  return renderWithProviders(
    <Routes>
      <Route
        path="/admin/candidates/:recordId/threads/:threadId"
        element={<AdminCandidateThreadPage />}
      />
    </Routes>,
    "/admin/candidates/r1/threads/t1",
  );
}

beforeEach(async () => {
  await i18n.changeLanguage("en");
});
afterEach(() => vi.restoreAllMocks());

describe("AdminCandidateThreadsPanel (threads 22.1, 22.2, 22.5, 22.8)", () => {
  it("shows the empty state, and the visibility notice beside the start form", async () => {
    vi.spyOn(api, "get").mockResolvedValue({ data: { items: [] } });
    renderWithProviders(<AdminCandidateThreadsPanel recordId="r1" />);
    fireEvent.click(
      await screen.findByRole("button", { name: "Start a thread" }),
    );
    expect(screen.getByTestId("candidate-visible-notice")).toHaveTextContent(
      "The candidate can read every message",
    );
  });

  it("lists the record's threads", async () => {
    const get = vi
      .spyOn(api, "get")
      .mockResolvedValue({ data: { items: [SUMMARY] } });
    renderWithProviders(<AdminCandidateThreadsPanel recordId="r1" />);
    expect(await screen.findByText("Follow-up")).toBeInTheDocument();
    expect(get.mock.calls[0][0]).toBe(
      "/candidates/admin/candidates/r1/threads",
    );
  });
});

describe("AdminCandidateThreadPage (threads 22.4, 22.5, 22.9)", () => {
  it("shows the HL author's account id and the notice beside the reply form", async () => {
    vi.spyOn(api, "get").mockResolvedValue({
      data: { thread: SUMMARY, messages: [MESSAGE], cursor: "c1" },
    });
    renderThread();
    expect(await screen.findByTestId("message-author-id")).toHaveTextContent(
      "admin-7",
    );
    expect(screen.getByTestId("candidate-visible-notice")).toBeInTheDocument();
  });

  it("offers a retry and shows no message when the audited read fails", async () => {
    vi.spyOn(api, "get").mockRejectedValue(httpError(503, "audit_unavailable"));
    renderThread();
    expect(
      await screen.findByText("This thread could not be loaded."),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Try again" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Hi there")).toBeNull();
  });

  it("disables send and keeps the text once the thread is gone", async () => {
    vi.spyOn(api, "get").mockResolvedValue({
      data: { thread: SUMMARY, messages: [MESSAGE], cursor: "c1" },
    });
    vi.spyOn(api, "post").mockRejectedValue(httpError(404, "not_found"));
    renderThread();
    const box = await screen.findByLabelText("Reply");
    fireEvent.change(box, { target: { value: "Are you there?" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(
      await screen.findByText("This thread is no longer available."),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByRole("button", { name: "Send" })).toBeDisabled(),
    );
    expect(screen.getByLabelText("Reply")).toHaveValue("Are you there?");
  });
});
