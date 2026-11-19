import { fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import i18n from "@/i18n";
import { api } from "@/lib/api";
import type { Account } from "@/lib/auth/authApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();
const login = vi.fn();

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
  login: (credentials: unknown) => login(credentials),
}));

function account(role: Account["role"]): Account {
  return {
    id: "acc-1",
    email: "user@hasoub.org",
    role,
    account_state: "Active",
    created_at: "2026-10-17T00:00:00Z",
  };
}

const THREAD = {
  id: "t1",
  subject: "Deep linked thread",
  created_at: "2026-11-19T10:00:00Z",
  last_message_at: "2026-11-19T10:00:00Z",
  message_count: 1,
  candidate_record_id: "r1",
  anchor_type: "referral_job",
  referral_job_id: "j1",
  referrer_account_id: "ref-1",
};
const MESSAGE = {
  id: "m1",
  position: 1,
  author_label: "HL",
  author_account_id: "admin-1",
  body: "Opened from an email",
  created_at: "2026-11-19T10:00:00Z",
};

beforeEach(async () => {
  await i18n.changeLanguage("en");
  vi.spyOn(api, "get").mockImplementation(async (url: string) => {
    if (url.includes("/referrers/me/profile")) {
      return { data: { approval_state: "Approved" } };
    }
    if (url.endsWith("/events")) return { data: { items: [] } };
    return { data: { thread: THREAD, messages: [MESSAGE], cursor: "c1" } };
  });
});
afterEach(() => {
  clearSession();
  fetchMe.mockReset();
  login.mockReset();
  vi.restoreAllMocks();
});

describe("thread routes (threads 24.6, 24.10, 24.11)", () => {
  it("signs a signed-out user in and returns them to the addressed thread", async () => {
    login.mockImplementation(async () => {
      setTokens({ accessToken: "t", refreshToken: null });
      return {
        access_token: "t",
        refresh_token: null,
        token_type: "bearer",
        expires_in: 900,
      };
    });
    fetchMe.mockResolvedValue(account("Candidate"));
    renderWithProviders(<App />, "/candidate/threads/t1");
    expect(
      await screen.findByRole("heading", { name: "Sign in" }),
    ).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Email"), {
      target: { value: "user@hasoub.org" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "a-long-password" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("Opened from an email")).toBeInTheDocument();
  });

  it.each([
    ["Candidate", "/candidate/threads/t1"],
    ["HL_Admin", "/admin/candidates/r1/threads/t1"],
    ["Referrer", "/referrer/threads/t1"],
    ["HL_Admin", "/admin/referrer-threads/t1"],
  ] as const)("opens the %s thread route %s", async (role, path) => {
    setTokens({ accessToken: "t", refreshToken: null });
    fetchMe.mockResolvedValue(account(role));
    renderWithProviders(<App />, path);
    expect(await screen.findByText("Opened from an email")).toBeInTheDocument();
  });

  it.each([
    ["Referrer", "/candidate/threads/t1"],
    ["Candidate", "/referrer/threads/t1"],
    ["Candidate", "/admin/candidates/r1/threads/t1"],
    ["Referrer", "/admin/referrer-threads/t1"],
  ] as const)("shows not-authorized to a %s on %s", async (role, path) => {
    setTokens({ accessToken: "t", refreshToken: null });
    fetchMe.mockResolvedValue(account(role));
    renderWithProviders(<App />, path);
    expect(await screen.findByText("Not authorized")).toBeInTheDocument();
    expect(screen.queryByText("Opened from an email")).toBeNull();
  });
});
