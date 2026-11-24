// Feature: ui-integration-and-demo-readiness, Property 3: Route access matches the route table
import fc from "fast-check";
import { describe, expect, it } from "vitest";

import { ROLES } from "@/lib/auth/authApi";
import { canAccess, matchAppRoute } from "@/lib/routes/access";
import { ROUTES } from "@/lib/routes/routes";

const segment = fc.stringMatching(/^[A-Za-z0-9_-]{1,12}$/);

/** A concrete address for a route pattern, with a random query and hash. */
const addressOf = (pattern: string) =>
  fc
    .tuple(
      fc.array(segment, { minLength: 4, maxLength: 4 }),
      fc.option(segment),
      fc.option(segment),
    )
    .map(([values, query, hash]) => {
      let index = 0;
      const path = pattern.replace(/:[A-Za-z]+/g, () => {
        const value = values[index++] ?? "x";
        // Keep a parameter from colliding with a static sibling ("new").
        return value === "new" ? "n3w" : value;
      });
      return `${path}${query ? `?q=${query}` : ""}${hash ? `#${hash}` : ""}`;
    });

describe("Property 3: route access matches the route table (5.14, 8.12)", () => {
  it("canAccess is true iff the route allows the Role", () => {
    fc.assert(
      fc.property(
        fc.constantFrom(...ROLES),
        fc
          .constantFrom(...ROUTES)
          .chain((route) => addressOf(route.path).map((at) => ({ route, at }))),
        (role, { route, at }) => {
          expect(matchAppRoute(at)?.path).toBe(route.path);
          const expected =
            route.access !== "public" &&
            (route.access === "any" || route.access.includes(role));
          expect(canAccess(role, at)).toBe(expected);
        },
      ),
      { numRuns: 300 },
    );
  });
});
