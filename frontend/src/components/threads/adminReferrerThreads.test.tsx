import { fireEvent, screen } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import { api } from "@/lib/api";
import AdminJobDetailPage from "@/pages/AdminJobDetailPage";
import AdminReferrerAccountPage from "@/pages/AdminReferrerAccountPage";
import AdminReferrerThreadPage from "@/pages/AdminReferrerThreadPage";
import { renderWithProviders } from "@/test/renderWithProviders";

const THREAD = {
  id: "t1",
  subject: "Referral question",
  created_at: "2026-11-19T10:00:00Z",
  last_message_at: "2026-11-19T10:00:00Z",
  message_count: 1,
  anchor_type: "referral_job",
  referral_job_id: "j1",
  referrer_account_id: "ref-1",
};
const MESSAGE = {
  id: "m1",
  position: 1,
  author_label: "Referrer",
  author_account_id: "ref-1",
  body: "Can you help?",
  created_at: "2026-11-19T10:00:00Z",
};

function job(source: "Referral" | "HL_Posted") {
  return {
    id: "j1",
    title: "Backend Engineer",
    company_name: "Acme",
    location: "Haifa",
    is_remote: false,
    employment_type: "Full_Time",
    seniority: "Mid",
    description: "Build",
    salary: null,
    application_link: "https://acme.example",
    expiry_date: "2027-01-01",
    required_skills: [],
    nice_to_have_skills: [],
    source,
    posted_by: "ref-1",
    status: "Open",
    is_open: true,
    revision: 1,
    created_at: "2026-11-01T00:00:00Z",
    updated_at: "2026-11-01T00:00:00Z",
    allowed_transitions: [],
    closed_reason: null,
    closed_at: null,
    history: [],
  };
}

beforeEach(async () => {
  await i18n.changeLanguage("en");
});
afterEach(() => vi.restoreAllMocks());

function renderAt(path: string, route: string, element: React.ReactElement) {
  return renderWithProviders(
    <Routes>
      <Route path={route} element={element} />
    </Routes>,
    path,
  );
}

describe("admin Referrer thread panels (threads 22.3, 22.5)", () => {
  it("shows the panel with a start action on a referral job", async () => {
    vi.spyOn(api, "get").mockImplementation(async (url: string) =>
      url.endsWith("/threads")
        ? { data: { items: [THREAD] } }
        : { data: job("Referral") },
    );
    renderAt("/admin/jobs/j1", "/admin/jobs/:jobId", <AdminJobDetailPage />);
    expect(await screen.findByText("Referral question")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Start a thread" }));
    expect(screen.queryByTestId("candidate-visible-notice")).toBeNull();
  });

  it("offers no thread panel or start action on an HL-posted job", async () => {
    const get = vi
      .spyOn(api, "get")
      .mockResolvedValue({ data: job("HL_Posted") });
    renderAt("/admin/jobs/j1", "/admin/jobs/:jobId", <AdminJobDetailPage />);
    expect(await screen.findByText("Backend Engineer")).toBeInTheDocument();
    expect(screen.queryByText("Referrer threads")).toBeNull();
    expect(screen.queryByRole("button", { name: "Start a thread" })).toBeNull();
    expect(
      get.mock.calls.every(([url]) => !String(url).endsWith("/threads")),
    ).toBe(true);
  });

  it("lists account threads on the Referrer account page", async () => {
    const get = vi.spyOn(api, "get").mockResolvedValue({
      data: {
        items: [
          {
            ...THREAD,
            anchor_type: "referrer_account",
            referral_job_id: null,
          },
        ],
      },
    });
    renderAt(
      "/admin/referrers/ref-1",
      "/admin/referrers/:accountId",
      <AdminReferrerAccountPage />,
    );
    expect(await screen.findByText("Referral question")).toBeInTheDocument();
    expect(get.mock.calls[0][0]).toBe("/jobs/admin/referrers/ref-1/threads");
  });
});

describe("AdminReferrerThreadPage (threads 22.4, 13.5)", () => {
  it("shows author ids, no Candidate notice, and the event log", async () => {
    vi.spyOn(api, "get").mockImplementation(async (url: string) =>
      url.endsWith("/events")
        ? {
            data: {
              items: [
                {
                  id: "e1",
                  thread_id: "t1",
                  event_type: "Thread_Started",
                  actor_account_id: "ref-1",
                  author_label: "Referrer",
                  created_at: "2026-11-19T10:00:00Z",
                },
              ],
            },
          }
        : { data: { thread: THREAD, messages: [MESSAGE], cursor: "c1" } },
    );
    renderAt(
      "/admin/referrer-threads/t1",
      "/admin/referrer-threads/:threadId",
      <AdminReferrerThreadPage />,
    );
    expect(await screen.findByTestId("message-author-id")).toHaveTextContent(
      "ref-1",
    );
    expect(await screen.findByText("Thread started")).toBeInTheDocument();
    expect(screen.queryByTestId("candidate-visible-notice")).toBeNull();
    expect(screen.getByLabelText("Reply")).toBeInTheDocument();
  });
});
