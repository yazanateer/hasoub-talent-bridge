/**
 * Formatting in the Business_Day_Timezone (admin-dashboard-and-analytics
 * NFR 3.2). The server decides what "today" is; the browser only formats, so a
 * 23:30 meeting shows as 23:30 whatever the admin's own clock zone.
 */
export const BUSINESS_DAY_TIMEZONE: string =
  import.meta.env.VITE_BUSINESS_DAY_TIMEZONE || "Asia/Jerusalem";

export function formatTime(iso: string, language: string): string {
  return new Intl.DateTimeFormat(language, {
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
    timeZone: BUSINESS_DAY_TIMEZONE,
  }).format(new Date(iso));
}

export function formatDay(iso: string, language: string): string {
  return new Intl.DateTimeFormat(language, {
    dateStyle: "medium",
    timeZone: BUSINESS_DAY_TIMEZONE,
  }).format(new Date(iso));
}

/** `YYYY-MM-DD` of an instant in the business zone. */
export function businessDate(instant: Date): string {
  const parts = new Intl.DateTimeFormat("en-CA", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    timeZone: BUSINESS_DAY_TIMEZONE,
  }).formatToParts(instant);
  const part = (type: string) => parts.find((p) => p.type === type)?.value;
  return `${part("year")}-${part("month")}-${part("day")}`;
}

/** The default analytics period: the last twelve months, this month included (6.6). */
export function defaultPeriod(now: Date): { from: string; to: string } {
  const to = businessDate(now);
  const [year, month] = to.split("-").map(Number) as [number, number];
  const start = new Date(Date.UTC(year, month - 1 - 11, 1));
  const from = `${start.getUTCFullYear()}-${String(start.getUTCMonth() + 1).padStart(2, "0")}-01`;
  return { from, to };
}
