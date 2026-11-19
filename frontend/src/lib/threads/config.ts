/** Poll_Interval bounds and default, in whole seconds (threads Requirement 24.7). */
export const DEFAULT_POLL_INTERVAL_SECONDS = 15;
export const MIN_POLL_INTERVAL_SECONDS = 5;
export const MAX_POLL_INTERVAL_SECONDS = 300;

/**
 * The Poll_Interval from ``VITE_THREAD_POLL_INTERVAL_SECONDS``: a whole number of
 * seconds from 5 to 300, otherwise (absent, fractional, non-numeric or out of
 * range) the 15-second default.
 */
export function resolvePollIntervalSeconds(raw: string | undefined): number {
  if (raw === undefined || !/^\s*\d+\s*$/.test(raw)) {
    return DEFAULT_POLL_INTERVAL_SECONDS;
  }
  const value = Number(raw.trim());
  return value >= MIN_POLL_INTERVAL_SECONDS &&
    value <= MAX_POLL_INTERVAL_SECONDS
    ? value
    : DEFAULT_POLL_INTERVAL_SECONDS;
}

/** The configured Poll_Interval in milliseconds. */
export function pollIntervalMs(): number {
  return (
    resolvePollIntervalSeconds(
      import.meta.env.VITE_THREAD_POLL_INTERVAL_SECONDS,
    ) * 1000
  );
}

/** Thread_Subject and Message body limits, after trimming (Requirement 21.3). */
export const SUBJECT_MAX_LENGTH = 200;
export const BODY_MAX_LENGTH = 5000;
