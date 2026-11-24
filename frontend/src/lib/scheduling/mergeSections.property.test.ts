// Feature: ui-integration-and-demo-readiness, Property 8: Meeting sections partition the input
import fc from "fast-check";
import { describe, expect, it } from "vitest";

import { mergeMeetingSections } from "@/lib/scheduling/mergeSections";
import type { MeetingAdmin } from "@/lib/scheduling/schedulingApi";

const meetingArb = fc
  .record({
    id: fc.constantFrom("a", "b", "c", "d", "e", "f", "g", "h"),
    start: fc
      .integer({ min: 0, max: 10_000 })
      .map((minutes) =>
        new Date(Date.UTC(2026, 10, 1) + minutes * 60_000).toISOString(),
      ),
  })
  .map(
    ({ id, start }) =>
      ({
        id,
        record_id: `r-${id}`,
        status: "Confirmed",
        start,
        duration_minutes: 30,
        format: { kind: "video", detail: "x" },
        owner_admin_account_id: "admin",
        cancel_reason: null,
        cancelled_by_role: null,
        reschedule_requests: [],
        outcome: null,
      }) satisfies MeetingAdmin,
  );

describe("Property 8: meeting sections partition the input (7.3)", () => {
  it("keeps pending order, removes its ids from the rest, sorts and dedups", () => {
    fc.assert(
      fc.property(
        fc.uniqueArray(meetingArb, { selector: (m) => m.id, maxLength: 5 }),
        fc.array(meetingArb, { maxLength: 15 }),
        (pending, days) => {
          const { awaiting, other } = mergeMeetingSections(pending, days);
          expect(awaiting.map((m) => m.id)).toEqual(pending.map((m) => m.id));
          const awaitingIds = new Set(awaiting.map((m) => m.id));
          for (const m of other) expect(awaitingIds.has(m.id)).toBe(false);
          for (let i = 1; i < other.length; i += 1) {
            expect(Date.parse(other[i - 1]!.start)).toBeLessThanOrEqual(
              Date.parse(other[i]!.start),
            );
          }
          const all = [...awaiting, ...other].map((m) => m.id);
          expect(new Set(all).size).toBe(all.length);
          const inputIds = new Set([...pending, ...days].map((m) => m.id));
          expect(new Set(all)).toEqual(inputIds);
        },
      ),
      { numRuns: 300 },
    );
  });
});
