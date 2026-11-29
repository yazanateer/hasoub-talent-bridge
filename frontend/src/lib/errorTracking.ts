import * as Sentry from "@sentry/react";
import type { ErrorEvent } from "@sentry/react";

/**
 * Error tracking in the SPA, with Private_Candidate_Data kept out
 * (infra-baseline 1.4; requirements 7.3, 7.4). The same rules as the Services'
 * `backend/shared/shared/observability/sentry.py`:
 *
 * 1. `DATA_COLLECTION` turns off every category the SDK collects on its own.
 * 2. `scrubEvent` runs on every event and keeps only the request's method and
 *    path, the exception type and stack, and the log template.
 *
 * Without `VITE_SENTRY_DSN` (empty or "disabled", the local default) nothing is
 * initialised and nothing is sent.
 */

const DISABLED = new Set(["", "disabled", "off", "none"]);
export const REDACTED = "[redacted]";

export const DATA_COLLECTION = {
  userInfo: false,
  cookies: false,
  httpHeaders: { request: false, response: false },
  httpBodies: [],
  urlQueryParams: false,
  graphQL: { document: false, variables: false },
  genAI: { inputs: false, outputs: false },
  databaseQueryData: false,
  queues: false,
  stackFrameVariables: false,
} satisfies NonNullable<Sentry.BrowserOptions["dataCollection"]>;

const CONTEXT_KEYS = ["browser", "os", "device", "runtime", "trace"];

export function isEnabled(dsn: string | undefined): boolean {
  return !DISABLED.has((dsn ?? "").trim().toLowerCase());
}

/** The URL without its query string or fragment. */
function pathOnly(url: string): string {
  const cut = url.search(/[?#]/);
  return cut === -1 ? url : url.slice(0, cut);
}

/** Remove from `event` everything that may carry personal data; returns it. */
export function scrubEvent(event: ErrorEvent): ErrorEvent {
  if (event.request) {
    const { method, url } = event.request;
    event.request = {
      ...(method ? { method } : {}),
      ...(url ? { url: pathOnly(url) } : {}),
    };
  }
  for (const value of event.exception?.values ?? []) {
    if (value.value) value.value = REDACTED;
    for (const frame of value.stacktrace?.frames ?? []) delete frame.vars;
  }
  if (event.logentry) {
    delete event.logentry.params;
  }
  if (event.message) event.message = REDACTED;
  if (event.contexts) {
    event.contexts = Object.fromEntries(
      Object.entries(event.contexts).filter(([key]) =>
        CONTEXT_KEYS.includes(key),
      ),
    );
  }
  delete event.user;
  delete event.extra;
  delete event.breadcrumbs;
  return event;
}

interface ErrorTrackingConfig {
  dsn: string | undefined;
  release: string | undefined;
  environment: string;
}

/** Start error tracking; false, and nothing started, without a DSN. */
export function initErrorTracking(
  { dsn, release, environment }: ErrorTrackingConfig,
  init: typeof Sentry.init = Sentry.init,
): boolean {
  if (!isEnabled(dsn)) return false;
  init({
    dsn: dsn!.trim(),
    release: release?.trim() || "local",
    environment,
    dataCollection: DATA_COLLECTION,
    beforeSend: scrubEvent,
    beforeBreadcrumb: () => null,
    maxBreadcrumbs: 0,
    tracesSampleRate: 0,
    sendClientReports: false,
    initialScope: { tags: { service: "frontend" } },
  });
  return true;
}
