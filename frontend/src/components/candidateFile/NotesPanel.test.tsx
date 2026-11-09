import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { AxiosError, type AxiosResponse } from "axios";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as fileApi from "@/lib/candidateFile/candidateFileApi";
import type { AdminNote } from "@/lib/candidateFile/candidateFileApi";
import { renderWithProviders } from "@/test/renderWithProviders";

import { NotesPanel } from "./NotesPanel";

vi.mock("@/lib/candidateFile/candidateFileApi", async (importOriginal) => ({
  ...(await importOriginal<
    typeof import("@/lib/candidateFile/candidateFileApi")
  >()),
  createNote: vi.fn(),
  editNote: vi.fn(),
  deleteNote: vi.fn(),
}));
const api = vi.mocked(fileApi);

const NOTES: AdminNote[] = [
  {
    id: "n1",
    record_id: "r1",
    tier: "Human_Only",
    body: "ملاحظة mixed עברית",
    author_identifier: "admin-1",
    created_at: "2026-11-01T10:00:00Z",
    updated_at: "2026-11-01T10:00:00Z",
  },
  {
    id: "n2",
    record_id: "r1",
    tier: "AI_Usable",
    body: "Strong Python",
    author_identifier: "admin-2",
    created_at: "2026-11-01T11:00:00Z",
    updated_at: "2026-11-01T12:00:00Z",
  },
];

afterEach(async () => {
  vi.clearAllMocks();
  await act(() => i18n.changeLanguage("en"));
});

describe("NotesPanel", () => {
  it("has no default tier and keeps Save disabled until the note is valid", async () => {
    api.createNote.mockResolvedValue(NOTES[0]);
    renderWithProviders(
      <NotesPanel recordId="r1" notes={[]} currentAccountId="admin-1" />,
    );
    const radios = screen.getAllByRole("radio");
    expect(radios).toHaveLength(2);
    radios.forEach((radio) => expect(radio).not.toBeChecked());
    const save = screen.getByRole("button", { name: "Save note" });
    expect(save).toBeDisabled();

    fireEvent.change(screen.getByLabelText("Note"), {
      target: { value: "  hello  " },
    });
    await waitFor(() => expect(save).toBeDisabled());
    fireEvent.click(
      screen.getByRole("radio", { name: "Human only, never used by AI" }),
    );
    await waitFor(() => expect(save).toBeEnabled());
    fireEvent.click(save);
    await waitFor(() =>
      expect(api.createNote).toHaveBeenCalledWith("r1", {
        tier: "Human_Only",
        body: "hello",
      }),
    );
  });

  it("labels each tier and shows edit controls only on the author's notes", () => {
    renderWithProviders(
      <NotesPanel recordId="r1" notes={NOTES} currentAccountId="admin-1" />,
    );
    const tiers = screen.getAllByTestId("note-tier").map((n) => n.textContent);
    expect(tiers).toEqual([
      "Human only, never used by AI",
      "AI may use this note",
    ]);
    expect(screen.getAllByRole("button", { name: "Edit" })).toHaveLength(1);
    expect(screen.getByText("ملاحظة mixed עברית")).toHaveAttribute(
      "dir",
      "auto",
    );
  });

  it("labels tiers in Arabic and Hebrew", async () => {
    renderWithProviders(
      <NotesPanel recordId="r1" notes={NOTES} currentAccountId="admin-1" />,
    );
    const badges = () =>
      screen.getAllByTestId("note-tier").map((n) => n.textContent);
    await act(() => i18n.changeLanguage("ar"));
    expect(badges()).toEqual([
      "للبشر فقط، لا يستخدمها الذكاء الاصطناعي أبدًا",
      "يمكن للذكاء الاصطناعي استخدام هذه الملاحظة",
    ]);
    await act(() => i18n.changeLanguage("he"));
    expect(badges()).toEqual([
      "לבני אדם בלבד, לעולם לא בשימוש ה-AI",
      "ה-AI רשאי להשתמש בהערה הזו",
    ]);
  });

  it("shows a localized reason when a note is rejected", async () => {
    api.deleteNote.mockRejectedValue(
      new AxiosError("failed", "ERR", undefined, undefined, {
        status: 404,
        data: { error: { code: "not_found", message: "Not found." } },
      } as AxiosResponse),
    );
    renderWithProviders(
      <NotesPanel recordId="r1" notes={NOTES} currentAccountId="admin-1" />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "This note or candidate no longer exists.",
    );
  });
});
