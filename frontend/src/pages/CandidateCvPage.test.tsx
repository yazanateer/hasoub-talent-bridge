import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { AxiosError, type AxiosResponse } from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as cvApi from "@/lib/cv/cvApi";
import type { CvDocument, CvVersion, ParseStatus } from "@/lib/cv/cvApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import CandidateCvPage from "./CandidateCvPage";

vi.mock("@/lib/cv/cvApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/cv/cvApi")>()),
  fetchOwnCv: vi.fn(),
  uploadCv: vi.fn(),
  fetchExtraction: vi.fn(),
  submitCorrections: vi.fn(),
  confirmCv: vi.fn(),
  retryCvParse: vi.fn(),
  fetchCvFileAccess: vi.fn(),
}));
const api = vi.mocked(cvApi);

function version(status: ParseStatus): CvVersion {
  return {
    id: "v1",
    parse_status: status,
    original_file_name: "cv.pdf",
    detected_file_type: "application/pdf",
    file_size_bytes: 100,
    uploaded_at: "2026-10-25T12:00:00Z",
    is_current: true,
    corrections: null,
    confirmed_facts:
      status === "Confirmed" ? { email: "dana@example.com" } : null,
    confirmed_at: null,
  };
}

function documentWith(status: ParseStatus): CvDocument {
  return {
    id: "d1",
    current_version_id: "v1",
    current_facts: null,
    versions: [version(status)],
  };
}

function rejection(status: number, data: unknown): AxiosError {
  return new AxiosError("failed", "ERR_BAD_REQUEST", undefined, undefined, {
    status,
    data,
  } as AxiosResponse);
}

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("CandidateCvPage", () => {
  it("submits the chosen file and shows a localized rule message on rejection", async () => {
    api.fetchOwnCv.mockResolvedValue(null);
    api.uploadCv.mockRejectedValue(
      rejection(422, {
        error: { code: "cv_file_too_large", max_file_size_bytes: 10485760 },
      }),
    );
    renderWithProviders(<CandidateCvPage />);

    expect(
      await screen.findByText("You have not uploaded a CV yet."),
    ).toBeInTheDocument();
    const file = new File(["x"], "cv.pdf", { type: "application/pdf" });
    fireEvent.change(screen.getByLabelText("Upload your CV"), {
      target: { files: [file] },
    });
    fireEvent.click(screen.getByRole("button", { name: "Upload" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This file is too large. The maximum size is 10 MB.",
    );
    expect(api.uploadCv).toHaveBeenCalledWith(file);
  });

  it("names the file-type rule when the type is rejected", async () => {
    api.fetchOwnCv.mockResolvedValue(null);
    api.uploadCv.mockRejectedValue(
      rejection(422, { error: { code: "cv_file_type_not_accepted" } }),
    );
    renderWithProviders(<CandidateCvPage />);
    fireEvent.change(await screen.findByLabelText("Upload your CV"), {
      target: { files: [new File(["x"], "cv.pdf")] },
    });
    fireEvent.click(screen.getByRole("button", { name: "Upload" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This file type is not accepted.",
    );
  });

  it.each([
    ["Uploaded", "Uploaded"],
    ["Parsing", "Reading your CV"],
    ["Parsed", "Ready for your review"],
    ["Confirmed", "Confirmed"],
    ["Failed", "Could not be read"],
  ] as const)("shows the %s status", async (status, label) => {
    api.fetchOwnCv.mockResolvedValue(documentWith(status));
    api.fetchExtraction.mockResolvedValue({ version_id: "v1", fields: [] });
    renderWithProviders(<CandidateCvPage />);
    expect(await screen.findByTestId("cv-parse-status")).toHaveTextContent(
      label,
    );
  });

  it("presents fields with confidence and source, and confirms explicitly", async () => {
    api.fetchOwnCv.mockResolvedValue(documentWith("Parsed"));
    api.fetchExtraction.mockResolvedValue({
      version_id: "v1",
      fields: [
        {
          name: "email",
          value: "dana@example.com",
          confidence: 0.95,
          provenance: { start: 0, end: 16, text: "dana@example.com" },
          corrected_value: null,
        },
        {
          name: "skill_1",
          value: "Pyhton",
          confidence: 0.4,
          provenance: { start: 20, end: 26, text: "Pyhton" },
          corrected_value: null,
        },
      ],
    });
    api.confirmCv.mockResolvedValue(version("Confirmed"));
    renderWithProviders(<CandidateCvPage />);

    expect(await screen.findAllByTestId("cv-field")).toHaveLength(2);
    expect(screen.getByText("Confidence: high (95%)")).toBeInTheDocument();
    expect(screen.getByText("Confidence: low (40%)")).toBeInTheDocument();
    const skill = screen.getByLabelText("Skill 1");
    fireEvent.change(skill, { target: { value: "Python" } });

    const confirm = screen.getByRole("button", { name: "Confirm details" });
    expect(confirm).toBeDisabled();
    fireEvent.click(
      screen.getByLabelText(
        "I have reviewed these details and they are correct.",
      ),
    );
    fireEvent.click(confirm);
    await waitFor(() =>
      expect(api.confirmCv).toHaveBeenCalledWith("v1", { skill_1: "Python" }),
    );
  });

  const parsedExtraction = {
    version_id: "v1",
    fields: [
      {
        name: "skill_1",
        value: "Pyhton",
        confidence: 0.4,
        provenance: { start: 20, end: 26, text: "Pyhton" },
        corrected_value: null,
      },
    ],
  };

  function confirmReview() {
    fireEvent.change(screen.getByLabelText("Skill 1"), {
      target: { value: "Python" },
    });
    fireEvent.click(
      screen.getByLabelText(
        "I have reviewed these details and they are correct.",
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Confirm details" }));
  }

  it("links to the matches page after a successful confirm", async () => {
    api.fetchOwnCv
      .mockResolvedValueOnce(documentWith("Parsed"))
      .mockResolvedValue(documentWith("Confirmed"));
    api.fetchExtraction.mockResolvedValue(parsedExtraction);
    api.confirmCv.mockResolvedValue(version("Confirmed"));
    renderWithProviders(<CandidateCvPage />);

    await screen.findByLabelText("Skill 1");
    expect(
      screen.queryByRole("link", { name: "See your job matches" }),
    ).not.toBeInTheDocument();
    confirmReview();

    const link = await screen.findByRole("link", {
      name: "See your job matches",
    });
    expect(link).toHaveAttribute("href", "/candidate/matches");
  });

  it("shows the error, no link and keeps the edits when confirm fails", async () => {
    api.fetchOwnCv.mockResolvedValue(documentWith("Parsed"));
    api.fetchExtraction.mockResolvedValue(parsedExtraction);
    api.confirmCv.mockRejectedValue(rejection(500, {}));
    renderWithProviders(<CandidateCvPage />);

    await screen.findByLabelText("Skill 1");
    confirmReview();

    await waitFor(() => expect(api.confirmCv).toHaveBeenCalled());
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "See your job matches" }),
    ).not.toBeInTheDocument();
    expect(screen.getByLabelText("Skill 1")).toHaveValue("Python");
  });

  it("offers a retry when parsing failed", async () => {
    api.fetchOwnCv.mockResolvedValue(documentWith("Failed"));
    api.retryCvParse.mockResolvedValue(version("Parsing"));
    renderWithProviders(<CandidateCvPage />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "We could not read your CV.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(api.retryCvParse).toHaveBeenCalledWith("v1"));
  });

  it("renders in Arabic with a right-to-left document", async () => {
    await act(() => i18n.changeLanguage("ar"));
    api.fetchOwnCv.mockResolvedValue(documentWith("Failed"));
    renderWithProviders(<CandidateCvPage />);
    expect(
      await screen.findByRole("heading", { name: "سيرتك الذاتية" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "حاول مجددًا" }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
  });
});
