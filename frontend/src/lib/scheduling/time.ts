/**
 * Show a UTC instant in the viewer's local time zone, with the zone name next
 * to the time (Requirement 14.5).
 */
export function formatInstant(
  isoUtc: string,
  locale: string,
  timeZone?: string,
): string {
  return new Intl.DateTimeFormat(locale, {
    year: "numeric",
    month: "short",
    day: "numeric",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    timeZoneName: "short",
    timeZone,
  }).format(new Date(isoUtc));
}

/**
 * Convert a `datetime-local` value (viewer's local time, no zone) to an ISO
 * 8601 instant in UTC; null when the value is not a valid date and time.
 */
export function toUtcIso(localValue: string): string | null {
  if (!/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(localValue)) return null;
  const date = new Date(localValue);
  return Number.isNaN(date.getTime()) ? null : date.toISOString();
}

/** The viewer's UTC offset in minutes for `date` (east of UTC is positive). */
export function utcOffsetMinutes(date: Date = new Date()): number {
  return -date.getTimezoneOffset();
}
