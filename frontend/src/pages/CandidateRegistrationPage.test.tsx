import { fireEvent, screen } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as candidatesApi from "@/lib/candidates/candidatesApi";
import type {
  CandidateProfile,
  CandidateRecord,
} from "@/lib/candidates/candidatesApi";
import { peekIntent, rememberReturnTarget } from "@/lib/auth/returnIntent";
import {
  RETURN_STORAGE_KEY,
  peekReturnLocation,
  postSignInDestination,
  takeReturnLocation,
} from "@/lib/auth/returnLocation";
import { landingPath } from "@/lib/routes/access";
import { renderWithProviders } from "@/test/renderWithProviders";

import CandidateRegistrationPage from "./CandidateRegistrationPage";

vi.mock("@/lib/candidates/candidatesApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/candidates/candidatesApi")>()),
  fetchOwnRecord: vi.fn(),
  registerCandidate: vi.fn(),
}));
// The form itself has its own tests; here it only submits.
vi.mock("@/components/CandidateProfileForm", () => ({
  CandidateProfileForm: ({
    onSubmit,
    submitLabel,
  }: {
    onSubmit: (profile: CandidateProfile) => Promise<void>;
    submitLabel: string;
  }) => (
    <button onClick={() => void onSubmit({} as CandidateProfile)}>
      {submitLabel}
    </button>
  ),
}));
const api = vi.mocked(candidatesApi);

function Where() {
  return <p data-testid="where">{useLocation().pathname}</p>;
}

function renderPage() {
  return renderWithProviders(
    <Routes>
      <Route
        path="/candidate/register"
        element={<CandidateRegistrationPage />}
      />
      <Route path="*" element={<Where />} />
    </Routes>,
    "/candidate/register",
  );
}

afterEach(() => {
  window.sessionStorage.clear();
  vi.resetAllMocks();
});

describe("CandidateRegistrationPage return (public-job-board 3.4)", () => {
  it.each([
    ["/candidate/jobs/job-1", "/candidate/jobs/job-1"],
    [null, "/candidate/profile"],
    ["/candidate/threads", "/candidate/profile"],
  ])(
    "with %s stored, goes to %s after registering",
    async (stored, expected) => {
      if (stored) window.sessionStorage.setItem(RETURN_STORAGE_KEY, stored);
      api.fetchOwnRecord.mockResolvedValue(null);
      api.registerCandidate.mockResolvedValue({
        lifecycle_state: "Registered",
      } as unknown as CandidateRecord);
      renderPage();

      fireEvent.click(
        await screen.findByRole("button", { name: "Submit registration" }),
      );

      expect(await screen.findByTestId("where")).toHaveTextContent(expected);
      expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBeNull();
    },
  );

  it("sends a match_my_cv Visitor to the CV page and keeps the pair", async () => {
    rememberReturnTarget("/candidate/cv", "match_my_cv");
    api.fetchOwnRecord.mockResolvedValue(null);
    api.registerCandidate.mockResolvedValue({
      lifecycle_state: "Registered",
    } as unknown as CandidateRecord);
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "Submit registration" }),
    );

    expect(await screen.findByTestId("where")).toHaveTextContent(
      "/candidate/cv",
    );
    expect(peekIntent("/candidate/cv")).toBe("match_my_cv");
    expect(peekReturnLocation()).toBe("/candidate/cv");
  });

  it("returns a request_referral Visitor to the job and keeps the pair", async () => {
    rememberReturnTarget("/candidate/jobs/job-1", "request_referral");
    api.fetchOwnRecord.mockResolvedValue(null);
    api.registerCandidate.mockResolvedValue({
      lifecycle_state: "Registered",
    } as unknown as CandidateRecord);
    renderPage();

    fireEvent.click(
      await screen.findByRole("button", { name: "Submit registration" }),
    );

    expect(await screen.findByTestId("where")).toHaveTextContent(
      "/candidate/jobs/job-1",
    );
    expect(peekIntent("/candidate/jobs/job-1")).toBe("request_referral");
  });

  it("opens the account's home page after verification with no stored target", () => {
    expect(postSignInDestination("Candidate", takeReturnLocation())).toBe(
      landingPath("Candidate"),
    );
  });
});
