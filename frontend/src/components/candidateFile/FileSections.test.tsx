import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import "@/i18n";
import type { CandidateRecord } from "@/lib/candidates/candidatesApi";
import type { CvVersion } from "@/lib/cv/cvApi";

import { FileCvSection } from "./FileCvSection";
import { FileSections } from "./FileSections";
import { FileTimeline } from "./FileTimeline";

const RECORD: CandidateRecord = {
  id: "r1",
  full_name: "דנה Levi",
  contact_email: "dana@example.com",
  phone_number: "+972500000000",
  location: "حيفا",
  years_experience: 3,
  lifecycle_state: "Declined",
  decline_message: "Not this time",
  created_at: "2026-11-01T10:00:00Z",
  updated_at: "2026-11-01T10:00:00Z",
};

function version(
  id: string,
  extra: Partial<CvVersion & { file_available: boolean }> = {},
) {
  return {
    id,
    parse_status: "Confirmed" as const,
    original_file_name: `${id}.pdf`,
    detected_file_type: "application/pdf",
    file_size_bytes: 10,
    uploaded_at: "2026-11-01T10:00:00Z",
    is_current: id === "v1",
    corrections: null,
    confirmed_facts: null,
    confirmed_at: null,
    ...extra,
  };
}

describe("candidate file sections", () => {
  it("renders user text with automatic direction and the decline message", () => {
    render(<FileSections record={RECORD} />);
    expect(screen.getByText("דנה Levi")).toHaveAttribute("dir", "auto");
    expect(screen.getByText("Not this time")).toHaveAttribute("dir", "auto");
    expect(screen.getByTestId("file-lifecycle-state")).toHaveTextContent(
      "Declined",
    );
  });

  it("marks an unavailable original file and shows only confirmed facts", () => {
    render(
      <FileCvSection
        versions={[
          version("v1", { file_available: true }),
          version("v2", { file_available: false }),
        ]}
        currentFacts={{ email: "dana@example.com" }}
        onOpenOriginal={() => undefined}
      />,
    );
    expect(screen.getAllByTestId("file-cv-version")).toHaveLength(2);
    expect(
      screen.getByText("The original file is unavailable."),
    ).toBeInTheDocument();
    expect(screen.getAllByText("Open the original file")).toHaveLength(1);
    expect(screen.getByText("dana@example.com")).toBeInTheDocument();
  });

  it("says when no CV or facts exist", () => {
    render(<FileCvSection versions={[]} currentFacts={null} />);
    expect(screen.getByText("No CV has been uploaded.")).toBeInTheDocument();
    expect(
      screen.getByText("No CV information has been confirmed yet."),
    ).toBeInTheDocument();
  });

  it("labels events, isolates the actor and tolerates unknown event types", () => {
    const { container } = render(
      <FileTimeline
        entries={[
          {
            event_type: "note_created",
            from_state: null,
            to_state: null,
            created_at: "2026-11-01T10:00:00Z",
            actor_id: "admin-1",
          },
          {
            event_type: "something_new",
            from_state: null,
            to_state: null,
            created_at: "2026-11-01T11:00:00Z",
          },
        ]}
      />,
    );
    expect(screen.getByText("Note added")).toBeInTheDocument();
    expect(screen.getByText("Other event")).toBeInTheDocument();
    expect(container.querySelector("bdi")).toHaveTextContent("admin-1");
  });
});
