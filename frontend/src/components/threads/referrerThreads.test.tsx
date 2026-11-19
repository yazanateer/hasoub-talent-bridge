import { fireEvent, screen } from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import { api } from "@/lib/api";
import ReferrerThreadPage from "@/pages/ReferrerThreadPage";
import ReferrerThreadsPage from "@/pages/ReferrerThreadsPage";
import { renderWithProviders } from "@/test/renderWithProviders";

const ACCOUNT_THREAD = {
  id: "t1",
  subject: "About my account",
  created_at: "2026-11-19T10:00:00Z",
  last_message_at: "2026-11-19T11:00:00Z",
  message_count: 2,
  anchor_type: "referrer_account",
  referral_job_id: null,
};
const JOB_THREAD = {
  ...ACCOUNT_THREAD,
  id: "t2",
  subject: "About my job",
  anchor_type: "referral_job",
  referral_job_id: "j1",
};
const MESSAGE = {
  id: "m1",
  position: 1,
  author_label: "HL",
  body: "Hello referrer",
  created_at: "2026-11-19T10:00:00Z",
};

function profile(state: string) {
  return { data: { approval_state: state, full_name: "R" } };
}

function stubGets(
  state: string,
  threads: unknown[] = [ACCOUNT_THREAD, JOB_THREAD],
) {
  return vi.spyOn(api, "get").mockImplementation(async (url: string) => {
    if (url.includes("/referrers/me/profile")) return profile(state);
    if (url.endsWith("/referrer/threads")) return { data: { items: threads } };
    return {
      data: { thread: ACCOUNT_THREAD, messages: [MESSAGE], cursor: "c1" },
    };
  });
}

function notApproved(): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError("x", "ERR", { headers }, null, {
    status: 403,
    statusText: "",
    headers,
    config: { headers },
    data: { error: { code: "referrer_not_approved", message: "x" } },
  });
}

beforeEach(async () => {
  await i18n.changeLanguage("en");
});
afterEach(() => vi.restoreAllMocks());

describe("ReferrerThreadsPage (threads 23.2, 23.5, 23.7)", () => {
  it("lists account and job threads with the start action when approved", async () => {
    stubGets("Approved");
    renderWithProviders(<ReferrerThreadsPage />);
    expect(await screen.findByText("About my account")).toBeInTheDocument();
    expect(screen.getByText("About my job")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Start a thread" }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("referrer-not-approved")).toBeNull();
  });

  it("shows existing threads and the approval notice, with no start action", async () => {
    stubGets("Pending_Approval");
    renderWithProviders(<ReferrerThreadsPage />);
    expect(await screen.findByText("About my account")).toBeInTheDocument();
    expect(screen.getByTestId("referrer-not-approved")).toHaveTextContent(
      "once your account is approved",
    );
    expect(screen.queryByRole("button", { name: "Start a thread" })).toBeNull();
  });

  it("offers start in the empty state only when approved", async () => {
    stubGets("Pending_Approval", []);
    renderWithProviders(<ReferrerThreadsPage />);
    expect((await screen.findAllByText("No conversations yet.")).length).toBe(
      2,
    );
    expect(screen.queryByRole("button", { name: "Start a thread" })).toBeNull();
  });
});

describe("ReferrerThreadPage (threads 23.3, 23.5, 23.8)", () => {
  function renderThread() {
    return renderWithProviders(
      <Routes>
        <Route
          path="/referrer/threads/:threadId"
          element={<ReferrerThreadPage />}
        />
      </Routes>,
      "/referrer/threads/t1",
    );
  }

  it("hides the reply form while not approved", async () => {
    stubGets("Pending_Approval");
    renderThread();
    expect(await screen.findByText("Hello referrer")).toBeInTheDocument();
    expect(screen.queryByLabelText("Reply")).toBeNull();
    expect(
      await screen.findByTestId("referrer-not-approved"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("message-author-id")).toBeNull();
  });

  it("swaps the send action for the notice when the server says not approved", async () => {
    stubGets("Approved");
    vi.spyOn(api, "post").mockRejectedValue(notApproved());
    renderThread();
    const box = await screen.findByLabelText("Reply");
    fireEvent.change(box, { target: { value: "keep me" } });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(
      await screen.findByText(
        "You can send new messages once your account is approved.",
      ),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Reply")).toHaveValue("keep me");
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
    expect(screen.queryByText("Not authorized")).toBeNull();
  });
});
