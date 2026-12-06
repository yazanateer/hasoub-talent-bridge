import { act, fireEvent, screen } from "@testing-library/react";
import {
  AxiosError,
  AxiosHeaders,
  type AxiosAdapter,
  type InternalAxiosRequestConfig,
} from "axios";
import { Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import { api } from "@/lib/api";
import { setNavigator } from "@/lib/auth/navigation";
import { SESSION_EXPIRED_KEY } from "@/lib/auth/refresh";
import {
  INTENT_STORAGE_KEY,
  peekIntent,
  rememberReturnTarget,
} from "@/lib/auth/returnIntent";
import { RETURN_STORAGE_KEY } from "@/lib/auth/returnLocation";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import * as candidatesApi from "@/lib/candidates/candidatesApi";
import type { CandidateRecord } from "@/lib/candidates/candidatesApi";
import { CANDIDATE_CV_PATH } from "@/lib/candidates/paths";
import * as cvApi from "@/lib/cv/cvApi";
import type { CvDocument, ParseStatus } from "@/lib/cv/cvApi";
import { renderWithProviders } from "@/test/renderWithProviders";
import CandidateCvPage from "@/pages/CandidateCvPage";

import { STATUS_CHECK_TIMEOUT_MS } from "./MatchIntentGate";

vi.mock("@/lib/candidates/candidatesApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/candidates/candidatesApi")>()),
  fetchOwnRecord: vi.fn(),
}));
vi.mock("@/lib/cv/cvApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/cv/cvApi")>()),
  fetchOwnCv: vi.fn(),
  fetchExtraction: vi.fn(),
  uploadCv: vi.fn(),
}));
const candidates = vi.mocked(candidatesApi);
const cv = vi.mocked(cvApi);

function documentWith(status: ParseStatus): CvDocument {
  return {
    id: "d1",
    current_version_id: "v1",
    current_facts: null,
    versions: [
      {
        id: "v1",
        parse_status: status,
        original_file_name: "cv.pdf",
        detected_file_type: "application/pdf",
        file_size_bytes: 100,
        uploaded_at: "2026-10-25T12:00:00Z",
        is_current: true,
        corrections: null,
        confirmed_facts: status === "Confirmed" ? { email: "a@b.co" } : null,
        confirmed_at: null,
      },
    ],
  };
}

const RECORD = { id: "r1" } as CandidateRecord;

function renderPage() {
  return renderWithProviders(
    <Routes>
      <Route path={CANDIDATE_CV_PATH} element={<CandidateCvPage />} />
      <Route path="/candidate/register" element={<p>registration page</p>} />
      <Route path="/candidate/matches" element={<p>matches page</p>} />
    </Routes>,
    CANDIDATE_CV_PATH,
  );
}

beforeEach(() => {
  window.sessionStorage.clear();
});
afterEach(async () => {
  vi.useRealTimers();
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("MatchIntentGate with the match_my_cv Intent", () => {
  beforeEach(() => rememberReturnTarget(CANDIDATE_CV_PATH, "match_my_cv"));

  it("sends a Candidate without a record to registration and keeps the pair", async () => {
    candidates.fetchOwnRecord.mockResolvedValue(null);
    cv.fetchOwnCv.mockResolvedValue(null);
    renderPage();
    expect(await screen.findByText("registration page")).toBeInTheDocument();
    expect(peekIntent(CANDIDATE_CV_PATH)).toBe("match_my_cv");
    expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBe(
      CANDIDATE_CV_PATH,
    );
  });

  it("sends a Candidate with a confirmed CV to Matches", async () => {
    candidates.fetchOwnRecord.mockResolvedValue(RECORD);
    cv.fetchOwnCv.mockResolvedValue(documentWith("Confirmed"));
    renderPage();
    expect(await screen.findByText("matches page")).toBeInTheDocument();
  });

  it("shows the existing review step for an unconfirmed CV, with no second upload", async () => {
    candidates.fetchOwnRecord.mockResolvedValue(RECORD);
    cv.fetchOwnCv.mockResolvedValue(documentWith("Parsed"));
    cv.fetchExtraction.mockResolvedValue({ version_id: "v1", fields: [] });
    renderPage();
    expect(await screen.findByTestId("cv-parse-status")).toHaveTextContent(
      "Ready for your review",
    );
    expect(
      screen.getAllByLabelText("Upload a new version of your CV"),
    ).toHaveLength(1);
    expect(screen.queryByLabelText("Upload your CV")).not.toBeInTheDocument();
  });

  it("shows the upload when there is no CV", async () => {
    candidates.fetchOwnRecord.mockResolvedValue(RECORD);
    cv.fetchOwnCv.mockResolvedValue(null);
    renderPage();
    expect(await screen.findByLabelText("Upload your CV")).toBeInTheDocument();
  });

  it("shows an error with retry after 5 seconds and keeps the pair", async () => {
    vi.useFakeTimers();
    candidates.fetchOwnRecord.mockReturnValue(new Promise(() => {}));
    cv.fetchOwnCv.mockReturnValue(new Promise(() => {}));
    renderPage();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(STATUS_CHECK_TIMEOUT_MS));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "We could not check the status of your CV.",
    );
    expect(peekIntent(CANDIDATE_CV_PATH)).toBe("match_my_cv");
    expect(window.sessionStorage.getItem(INTENT_STORAGE_KEY)).not.toBeNull();

    candidates.fetchOwnRecord.mockResolvedValue(RECORD);
    cv.fetchOwnCv.mockResolvedValue(documentWith("Confirmed"));
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await act(() => vi.advanceTimersByTimeAsync(100));
    expect(candidates.fetchOwnRecord).toHaveBeenCalledTimes(2);
    expect(screen.getByText("matches page")).toBeInTheDocument();
  });
});

describe("MatchIntentGate without an Intent", () => {
  it("leaves the page unchanged and does not read the record", async () => {
    cv.fetchOwnCv.mockResolvedValue(documentWith("Confirmed"));
    renderPage();
    expect(await screen.findByTestId("cv-parse-status")).toHaveTextContent(
      "Confirmed",
    );
    expect(candidates.fetchOwnRecord).not.toHaveBeenCalled();
  });
});

describe("session expiry on the CV page", () => {
  const navigate = vi.fn();
  let restore: () => void;
  beforeEach(() => {
    navigate.mockReset();
    restore = setNavigator(navigate);
    setTokens({ accessToken: "T1", refreshToken: "R1" });
    window.history.replaceState(null, "", CANDIDATE_CV_PATH);
    rememberReturnTarget(CANDIDATE_CV_PATH, "match_my_cv");
  });
  afterEach(() => {
    restore();
    clearSession();
    window.history.replaceState(null, "", "/");
  });

  it("prompts sign-in within 2 seconds and returns to the same page", async () => {
    const adapter: AxiosAdapter = async (
      config: InternalAxiosRequestConfig,
    ) => {
      const response = {
        data: {},
        status: 401,
        statusText: "",
        headers: new AxiosHeaders(),
        config,
      };
      throw new AxiosError("failed", "401", config, null, response);
    };
    candidates.fetchOwnRecord.mockImplementation(async () => {
      const { data } = await api.get<CandidateRecord>("/candidates/me", {
        adapter,
      });
      return data;
    });
    cv.fetchOwnCv.mockResolvedValue(null);

    renderPage();
    const started = Date.now();
    await vi.waitFor(() => expect(navigate).toHaveBeenCalledWith("/sign-in"), {
      timeout: 2000,
    });
    expect(Date.now() - started).toBeLessThan(2000);
    expect(window.sessionStorage.getItem(SESSION_EXPIRED_KEY)).toBe("1");
    expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBe(
      CANDIDATE_CV_PATH,
    );
    expect(peekIntent(CANDIDATE_CV_PATH)).toBe("match_my_cv");
  });
});
