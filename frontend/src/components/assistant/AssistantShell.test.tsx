import { screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import App from "@/App";
import i18n from "@/i18n";
import * as assistantApi from "@/lib/assistant/assistantApi";
import type { Account } from "@/lib/auth/authApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import * as candidatesApi from "@/lib/candidates/candidatesApi";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));
vi.mock("@/lib/candidates/candidatesApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/candidates/candidatesApi")>()),
  fetchOwnRecord: vi.fn(),
}));
vi.mock("@/lib/assistant/assistantApi", async (importOriginal) => ({
  ...(await importOriginal<typeof assistantApi>()),
  fetchAssistantStatus: vi.fn(),
}));

afterEach(async () => {
  clearSession();
  vi.resetAllMocks();
  await i18n.changeLanguage("en");
});

describe("the Assistant in the shell (ai-help-assistant 1.1)", () => {
  it("sits in the header of a signed-in page, before the language switcher", async () => {
    setTokens({ accessToken: "t", refreshToken: null });
    fetchMe.mockResolvedValue({
      id: "acc-1",
      email: "user@example.org",
      role: "Candidate",
      account_state: "Active",
      created_at: "2026-10-17T00:00:00Z",
    });
    vi.mocked(candidatesApi.fetchOwnRecord).mockResolvedValue(null);
    vi.mocked(assistantApi.fetchAssistantStatus).mockResolvedValue({
      enabled: true,
      daily_limit: 20,
      question_max_chars: 500,
      remaining_today: 20,
    });

    renderWithProviders(<App />, "/home");

    const button = await screen.findByTestId("assistant-button");
    const header = screen.getByRole("banner");
    expect(within(header).getByTestId("assistant-button")).toBe(button);
    expect(button).toHaveAccessibleName("Ask the assistant");
    const languages = within(header).getByRole("group", { name: "Language" });
    expect(
      button.compareDocumentPosition(languages) &
        Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
    expect(assistantApi.fetchAssistantStatus).toHaveBeenCalledTimes(1);
  });
});
