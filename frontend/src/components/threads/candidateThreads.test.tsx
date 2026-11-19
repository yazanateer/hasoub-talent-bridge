import { fireEvent, screen, waitFor } from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CandidateThreadsSection } from "@/components/threads/CandidateThreadsSection";
import { SchedulingThreadPrompt } from "@/components/threads/SchedulingThreadPrompt";
import i18n from "@/i18n";
import { api } from "@/lib/api";
import CandidateThreadPage from "@/pages/CandidateThreadPage";
import { renderWithProviders } from "@/test/renderWithProviders";

const SUMMARY = {
  id: "t1",
  subject: "Interview prep",
  created_at: "2026-11-19T10:00:00Z",
  last_message_at: "2026-11-19T10:00:00Z",
  message_count: 1,
};
const MESSAGE = {
  id: "m1",
  position: 1,
  author_label: "HL",
  body: "Hello from HL",
  created_at: "2026-11-19T10:00:00Z",
};

function notFound(): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError("nf", "ERR", { headers }, null, {
    status: 404,
    statusText: "",
    headers,
    config: { headers },
    data: { error: { code: "not_found", message: "Not found." } },
  });
}

beforeEach(async () => {
  await i18n.changeLanguage("en");
});
afterEach(() => vi.restoreAllMocks());

function routes(ui: React.ReactNode) {
  return (
    <Routes>
      <Route path="/" element={ui} />
      <Route path="/candidate/threads/:threadId" element={<p>opened</p>} />
    </Routes>
  );
}

describe("CandidateThreadsSection (threads 21.1, 21.11, 21.12)", () => {
  it("lists the Candidate's threads with no HL identity", async () => {
    vi.spyOn(api, "get").mockResolvedValue({ data: { items: [SUMMARY] } });
    renderWithProviders(routes(<CandidateThreadsSection />));
    expect(await screen.findByText("Interview prep")).toBeInTheDocument();
    expect(screen.queryByText(/admin-1/)).toBeNull();
  });

  it("shows the empty state, starts a thread and opens it", async () => {
    vi.spyOn(api, "get").mockResolvedValue({ data: { items: [] } });
    const post = vi
      .spyOn(api, "post")
      .mockResolvedValue({ data: { thread: SUMMARY, message: MESSAGE } });
    renderWithProviders(routes(<CandidateThreadsSection />));
    fireEvent.click(
      await screen.findByRole("button", { name: "Start a thread" }),
    );
    fireEvent.change(screen.getByLabelText("Subject"), {
      target: { value: "Hi" },
    });
    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: "Q" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("opened")).toBeInTheDocument();
    expect(post.mock.calls[0][0]).toBe("/candidates/candidates/me/threads");
  });

  it("says threads are not available yet when there is no record", async () => {
    vi.spyOn(api, "get").mockRejectedValue(notFound());
    renderWithProviders(routes(<CandidateThreadsSection />));
    expect(
      await screen.findByText(/Threads are not available yet/),
    ).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Start a thread" })).toBeNull();
  });
});

describe("SchedulingThreadPrompt (threads 21.8)", () => {
  it("opens an empty form and creates nothing until submitted", async () => {
    const post = vi.spyOn(api, "post");
    renderWithProviders(routes(<SchedulingThreadPrompt />));
    fireEvent.click(screen.getByRole("button", { name: "Write to HL" }));
    expect(screen.getByLabelText("Subject")).toHaveValue("");
    expect(screen.getByLabelText("Message")).toHaveValue("");
    expect(post).not.toHaveBeenCalled();
  });
});

describe("CandidateThreadPage (threads 21.2, 21.9, 21.11, 24.12)", () => {
  it("shows messages labelled HL only and appends a reply", async () => {
    vi.spyOn(api, "get").mockResolvedValue({
      data: { thread: SUMMARY, messages: [MESSAGE], cursor: "c1" },
    });
    vi.spyOn(api, "post").mockResolvedValue({
      data: {
        ...MESSAGE,
        id: "m2",
        position: 2,
        author_label: "Candidate",
        body: "Thanks",
      },
    });
    renderWithProviders(
      <Routes>
        <Route
          path="/candidate/threads/:threadId"
          element={<CandidateThreadPage />}
        />
      </Routes>,
      "/candidate/threads/t1",
    );
    expect(await screen.findByText("Hello from HL")).toBeInTheDocument();
    expect(screen.queryByTestId("message-author-id")).toBeNull();
    fireEvent.change(screen.getByLabelText("Reply"), {
      target: { value: "Thanks" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByText("Thanks")).toBeInTheDocument();
    await waitFor(() => expect(screen.getByLabelText("Reply")).toHaveValue(""));
  });

  it("shows the not-found view for a missing or foreign thread", async () => {
    vi.spyOn(api, "get").mockRejectedValue(notFound());
    renderWithProviders(
      <Routes>
        <Route
          path="/candidate/threads/:threadId"
          element={<CandidateThreadPage />}
        />
      </Routes>,
      "/candidate/threads/zzz",
    );
    expect(await screen.findByText("Thread not found")).toBeInTheDocument();
  });
});
