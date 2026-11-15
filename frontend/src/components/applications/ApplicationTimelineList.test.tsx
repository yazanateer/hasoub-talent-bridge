import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import "@/i18n";
import { ApplicationTimelineList } from "@/components/applications/ApplicationTimelineList";
import { adminDetail } from "@/test/applicationFixtures";

describe("ApplicationTimelineList", () => {
  it("lists each entry with from, to, actor kind and the override marker", () => {
    const entries = [
      ...adminDetail().timeline,
      {
        from_status: "Submitted" as const,
        to_status: "Stale" as const,
        actor_id: "system",
        actor_kind: "System" as const,
        is_override: false,
        created_at: "2026-12-02T10:30:00Z",
      },
    ];
    render(<ApplicationTimelineList entries={entries} />);

    expect(screen.getByRole("table", { name: "Timeline" })).toBeInTheDocument();
    const rows = screen.getAllByTestId("timeline-entry");
    expect(rows).toHaveLength(3);

    const [created, overridden, staled] = rows.map((row) => within(row));
    expect(created!.getByText("Created")).toBeInTheDocument();
    expect(created!.getByText("Interested")).toBeInTheDocument();
    expect(created!.getByText("Candidate")).toBeInTheDocument();
    expect(created!.queryByTestId("override-marker")).not.toBeInTheDocument();

    expect(overridden!.getByText("HL Admin")).toBeInTheDocument();
    expect(overridden!.getByTestId("override-marker")).toHaveTextContent(
      "Override",
    );
    const actor = overridden!.getByText("33333333-3333-4333-8333-333333333333");
    expect(actor).toHaveAttribute("dir", "ltr");

    expect(staled!.getByText("System")).toBeInTheDocument();
    expect(staled!.getByText("Stale")).toBeInTheDocument();
    // The reserved system actor id is not shown as an account.
    expect(staled!.queryByText("system")).not.toBeInTheDocument();
  });
});
