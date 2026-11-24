import type { MeetingAdmin } from "@/lib/scheduling/schedulingApi";

export interface MeetingSections {
  /** Started, Confirmed, no outcome: oldest first, as the service returns. */
  awaiting: MeetingAdmin[];
  /** Every other meeting of the day window, soonest first, no duplicates. */
  other: MeetingAdmin[];
}

/**
 * Splits the overview into its two sections (requirement 7.3, Property 8):
 * the pending-outcome list in its given order, then the day meetings that are
 * not already in it, sorted by start, each id once.
 */
export function mergeMeetingSections(
  pending: readonly MeetingAdmin[],
  dayMeetings: readonly MeetingAdmin[],
): MeetingSections {
  const awaitingIds = new Set(pending.map((meeting) => meeting.id));
  const seen = new Set<string>();
  const other: MeetingAdmin[] = [];
  for (const meeting of dayMeetings) {
    if (awaitingIds.has(meeting.id) || seen.has(meeting.id)) continue;
    seen.add(meeting.id);
    other.push(meeting);
  }
  other.sort(
    (a, b) =>
      new Date(a.start).getTime() - new Date(b.start).getTime() ||
      a.id.localeCompare(b.id),
  );
  return { awaiting: [...pending], other };
}

/** Local calendar days `YYYY-MM-DD` starting at `from`, `count` of them. */
export function windowDays(from: Date, count: number): string[] {
  const days: string[] = [];
  for (let offset = 0; offset < count; offset += 1) {
    const day = new Date(
      from.getFullYear(),
      from.getMonth(),
      from.getDate() + offset,
    );
    const month = String(day.getMonth() + 1).padStart(2, "0");
    const date = String(day.getDate()).padStart(2, "0");
    days.push(`${day.getFullYear()}-${month}-${date}`);
  }
  return days;
}
