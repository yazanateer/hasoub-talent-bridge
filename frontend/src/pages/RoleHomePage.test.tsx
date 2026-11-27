import { act, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import App from "@/App";
import i18n from "@/i18n";
import type { Account } from "@/lib/auth/authApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import * as candidatesApi from "@/lib/candidates/candidatesApi";
import type { CandidateRecord } from "@/lib/candidates/candidatesApi";
import * as referrersApi from "@/lib/referrers/referrersApi";
import type { ReferrerProfile } from "@/lib/referrers/referrersApi";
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
vi.mock("@/lib/referrers/referrersApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/referrers/referrersApi")>()),
  fetchOwnReferrerProfile: vi.fn(),
}));

const candidates = vi.mocked(candidatesApi);
const referrers = vi.mocked(referrersApi);

function signInAs(role: Account["role"]) {
  fetchMe.mockResolvedValue({
    id: "acc-1",
    email: "person@example.org",
    role,
    account_state: "Active",
    created_at: "2026-10-01T00:00:00Z",
  });
}

beforeEach(() => {
  vi.resetAllMocks();
  setTokens({ accessToken: "t", refreshToken: null });
});

afterEach(async () => {
  clearSession();
  await act(() => i18n.changeLanguage("en"));
});

async function expectBandAboveOneHeading() {
  await screen.findByTestId("home-status");
  const headings = screen.getAllByRole("heading", { level: 1 });
  expect(headings).toHaveLength(1);
  const band = screen.getByTestId("brand-band");
  expect(
    band.compareDocumentPosition(headings[0]!) &
      Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
}

describe("Role home brand band (brand-theme 5.1, 5.4, 5.5)", () => {
  it("shows the band above the one heading on the Candidate home", async () => {
    signInAs("Candidate");
    candidates.fetchOwnRecord.mockResolvedValue({
      id: "r1",
      lifecycle_state: "Approved_Active",
    } as CandidateRecord);
    renderWithProviders(<App />, "/home");
    await expectBandAboveOneHeading();
  });

  it("shows the band above the one heading on the Referrer home", async () => {
    signInAs("Referrer");
    referrers.fetchOwnReferrerProfile.mockResolvedValue({
      approval_state: "Approved",
    } as ReferrerProfile);
    renderWithProviders(<App />, "/home");
    await expectBandAboveOneHeading();
  });

  it("shows no band while the status fails to load", async () => {
    signInAs("Candidate");
    candidates.fetchOwnRecord.mockRejectedValue(new Error("down"));
    renderWithProviders(<App />, "/home");
    expect(
      await screen.findByRole("button", { name: /try again/i }),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("brand-band")).toBeNull();
  });
});
