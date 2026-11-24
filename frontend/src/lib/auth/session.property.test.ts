// Feature: ui-integration-and-demo-readiness, Property 4: Return location is safe and permitted
// Feature: ui-integration-and-demo-readiness, Property 5: Single-flight session renewal
import {
  AxiosError,
  AxiosHeaders,
  type AxiosAdapter,
  type InternalAxiosRequestConfig,
} from "axios";
import fc from "fast-check";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { api } from "@/lib/api";
import { ROLES } from "@/lib/auth/authApi";
import { setNavigator } from "@/lib/auth/navigation";
import {
  postSignInDestination,
  sanitizeReturnLocation,
} from "@/lib/auth/returnLocation";
import { clearSession, getTokens, setTokens } from "@/lib/auth/sessionStore";
import { canAccess, landingPath } from "@/lib/routes/access";
import { ROUTES } from "@/lib/routes/routes";

const AUTH_SCREENS = [
  "/sign-in",
  "/register",
  "/verify-email",
  "/forgot-password",
  "/reset-password",
];

const locationArb = fc.oneof(
  fc.string({ maxLength: 60 }),
  fc.string({ maxLength: 60 }).map((tail) => `/${tail}`),
  fc.string({ maxLength: 30 }).map((tail) => `//${tail}`),
  fc.constantFrom(...ROUTES.map((route) => route.path.replace(/:\w+/g, "x"))),
  fc.constantFrom(...AUTH_SCREENS).map((path) => `${path}?a=1`),
  fc.constantFrom(
    "javascript:alert(1)",
    "/\\evil.example",
    "https://evil.example",
  ),
);

describe("Property 4: return location is safe and permitted (4.7, 4.8)", () => {
  it("sanitizes to null or a safe same-origin path", () => {
    fc.assert(
      fc.property(locationArb, (raw) => {
        const safe = sanitizeReturnLocation(raw);
        if (safe === null) return;
        expect(safe.startsWith("/")).toBe(true);
        expect(safe.startsWith("//")).toBe(false);
        expect(safe.startsWith("/\\")).toBe(false);
        expect(safe.length).toBeLessThanOrEqual(2048);
        expect(safe).not.toMatch(/^[a-z][a-z0-9+.-]*:/i);
        const pathname = safe.split(/[?#]/)[0];
        expect(AUTH_SCREENS).not.toContain(pathname);
      }),
      { numRuns: 500 },
    );
  });

  it("opens the stored location only when the Role may open it", () => {
    fc.assert(
      fc.property(fc.constantFrom(...ROLES), locationArb, (role, stored) => {
        const destination = postSignInDestination(role, stored);
        const safe = sanitizeReturnLocation(stored);
        if (safe && canAccess(role, safe)) expect(destination).toBe(safe);
        else expect(destination).toBe(landingPath(role));
      }),
      { numRuns: 500 },
    );
  });
});

describe("Property 5: single-flight session renewal (4.1-4.3)", () => {
  let restore: () => void;
  beforeEach(() => {
    restore = setNavigator(() => undefined);
  });
  afterEach(() => {
    restore();
    clearSession();
  });

  it("sends one renewal and repeats each request at most once", async () => {
    await fc.assert(
      fc.asyncProperty(
        fc.integer({ min: 1, max: 20 }),
        fc.array(fc.nat(5), { minLength: 20, maxLength: 20 }),
        fc.nat(5),
        async (count, delays, refreshDelay) => {
          setTokens({ accessToken: "T1", refreshToken: "R1" });
          let refreshCalls = 0;
          const sent = new Map<string, number>();
          const wait = (ms: number) =>
            new Promise((resolve) => setTimeout(resolve, ms));
          const adapter: AxiosAdapter = async (
            config: InternalAxiosRequestConfig,
          ) => {
            const response = (status: number, data: unknown) => ({
              data,
              status,
              statusText: String(status),
              headers: {},
              config,
            });
            if (config.url?.endsWith("/identity/auth/refresh")) {
              refreshCalls += 1;
              await wait(refreshDelay);
              return response(200, {
                access_token: "T2",
                refresh_token: "R2",
                token_type: "bearer",
                expires_in: 900,
              });
            }
            const id = String(config.params?.id);
            sent.set(id, (sent.get(id) ?? 0) + 1);
            await wait(delays[Number(id)] ?? 0);
            const auth = AxiosHeaders.from(config.headers).get("Authorization");
            if (auth === "Bearer T2") return response(200, { id });
            throw new AxiosError("401", "401", config, null, response(401, {}));
          };
          const results = await Promise.all(
            Array.from({ length: count }, (_, id) =>
              api.get("/candidates/x", { adapter, params: { id } }),
            ),
          );
          expect(refreshCalls).toBe(1);
          for (const [index, result] of results.entries()) {
            expect(result.data).toEqual({ id: String(index) });
          }
          for (const times of sent.values()) {
            expect(times).toBeLessThanOrEqual(2);
          }
          expect(getTokens()).toEqual({
            accessToken: "T2",
            refreshToken: "R2",
          });
        },
      ),
      { numRuns: 100 },
    );
  });
});
