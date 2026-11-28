import { fireEvent, screen } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import * as candidatesApi from "@/lib/candidates/candidatesApi";
import type {
  CandidateProfile,
  CandidateRecord,
} from "@/lib/candidates/candidatesApi";
import { RETURN_STORAGE_KEY } from "@/lib/auth/returnLocation";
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
});
