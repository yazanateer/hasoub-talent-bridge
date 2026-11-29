import * as Sentry from "@sentry/react";
import type { ErrorEvent } from "@sentry/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  DATA_COLLECTION,
  REDACTED,
  initErrorTracking,
  isEnabled,
  scrubEvent,
} from "@/lib/errorTracking";

const EMAIL = "dana.levi@example.org";
const CV_TEXT = "Senior backend engineer at Acme, 2019-2024";
const TOKEN = "Bearer eyJhbGciOiJIUzI1NiJ9.secret.signature";
const DSN = "https://public@o0.ingest.example.invalid/1";

function sampleEvent(): ErrorEvent {
  return {
    type: undefined,
    request: {
      method: "GET",
      url: `https://bridge.example/candidate/jobs?q=${EMAIL}#top`,
      query_string: `q=${EMAIL}`,
      headers: { Authorization: TOKEN },
      cookies: { session: "abc" },
      data: { summary: CV_TEXT },
    },
    exception: {
      values: [
        {
          type: "TypeError",
          value: `cannot read ${EMAIL}`,
          stacktrace: {
            frames: [{ function: "render", lineno: 3, vars: { email: EMAIL } }],
          },
        },
      ],
    },
    logentry: { message: "failed for %s", params: [EMAIL] },
    message: `failed for ${EMAIL}`,
    user: { email: EMAIL, ip_address: "10.0.0.7" },
    extra: { cv: CV_TEXT },
    breadcrumbs: [{ message: `GET /api/candidates?email=${EMAIL}` }],
    contexts: { browser: { name: "Chrome" }, candidate: { email: EMAIL } },
    tags: { service: "frontend" },
  };
}

afterEach(async () => {
  await Sentry.close();
  vi.restoreAllMocks();
});

describe("scrubEvent (infra-baseline 1.4; 7.4)", () => {
  it("removes personal data and keeps what locates the error", () => {
    const scrubbed = scrubEvent(sampleEvent());

    const text = JSON.stringify(scrubbed);
    for (const secret of [EMAIL, CV_TEXT, TOKEN, "session", "10.0.0.7"]) {
      expect(text, secret).not.toContain(secret);
    }
    expect(scrubbed.request).toEqual({
      method: "GET",
      url: "https://bridge.example/candidate/jobs",
    });
    const [exception] = scrubbed.exception!.values!;
    expect(exception!.type).toBe("TypeError");
    expect(exception!.value).toBe(REDACTED);
    expect(exception!.stacktrace!.frames).toEqual([
      { function: "render", lineno: 3 },
    ]);
    expect(scrubbed.logentry).toEqual({ message: "failed for %s" });
    expect(scrubbed.contexts).toEqual({ browser: { name: "Chrome" } });
    expect(scrubbed.tags).toEqual({ service: "frontend" });
  });

  it("accepts an event with no request or exception", () => {
    expect(scrubEvent({ type: undefined, level: "error" })).toEqual({
      type: undefined,
      level: "error",
    });
  });
});

describe("initErrorTracking (7.3)", () => {
  it.each([undefined, "", "  ", "disabled", "OFF", "none"])(
    "is off for %j and initialises nothing",
    (dsn) => {
      const init = vi.fn();
      expect(isEnabled(dsn)).toBe(false);
      expect(
        initErrorTracking({ dsn, release: "abc", environment: "test" }, init),
      ).toBe(false);
      expect(init).not.toHaveBeenCalled();
    },
  );

  it("starts with every collection category off and the scrubber", () => {
    const init = vi.fn();
    expect(
      initErrorTracking(
        { dsn: ` ${DSN} `, release: " a1b2c3d ", environment: "production" },
        init,
      ),
    ).toBe(true);

    const [options] = init.mock.calls[0]!;
    expect(options).toMatchObject({
      dsn: DSN,
      release: "a1b2c3d",
      environment: "production",
      maxBreadcrumbs: 0,
      tracesSampleRate: 0,
    });
    expect(options.dataCollection).toBe(DATA_COLLECTION);
    expect(options.beforeSend).toBe(scrubEvent);
    expect(options.beforeBreadcrumb({ message: EMAIL })).toBeNull();
    expect(DATA_COLLECTION).toMatchObject({
      userInfo: false,
      cookies: false,
      urlQueryParams: false,
      httpBodies: [],
      stackFrameVariables: false,
    });
  });

  it("reports the build's commit, or local without one", () => {
    const init = vi.fn();
    initErrorTracking({ dsn: DSN, release: undefined, environment: "x" }, init);
    expect(init.mock.calls[0]![0].release).toBe("local");
  });

  it("sends an error through the real SDK without personal data", async () => {
    const sent: string[] = [];
    const real: typeof Sentry.init = (options) =>
      Sentry.init({
        ...options,
        defaultIntegrations: false,
        transport: (transportOptions) =>
          Sentry.createTransport(transportOptions, async (request) => {
            sent.push(
              typeof request.body === "string"
                ? request.body
                : new TextDecoder().decode(request.body),
            );
            return { statusCode: 200 };
          }),
      });
    initErrorTracking(
      { dsn: DSN, release: "a1b2c3d", environment: "test" },
      real,
    );

    Sentry.captureException(new Error(`failed for ${EMAIL}`));
    await Sentry.flush(2000);

    const body = sent.join("\n");
    expect(body).toContain('"release":"a1b2c3d"');
    expect(body).toContain('"service":"frontend"');
    expect(body).not.toContain(EMAIL);
  });
});
