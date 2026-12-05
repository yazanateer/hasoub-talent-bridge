// Feature: ui-integration-and-demo-readiness, Property 1: Navigation entries depend on Role only
// Feature: ui-integration-and-demo-readiness, Property 2: Badge text
import fc from "fast-check";
import { describe, expect, it } from "vitest";

import { ROLES } from "@/lib/auth/authApi";
import { LIFECYCLE_STATES } from "@/lib/candidates/candidatesApi";
import {
  buildNav,
  formatBadge,
  NAV_BY_ROLE,
  type NavContext,
} from "@/lib/nav/navConfig";
import { APPROVAL_STATES } from "@/lib/referrers/referrersApi";

const EXPECTED = {
  Candidate: [
    "candidate.home",
    "candidate.profile",
    "candidate.file",
    "candidate.cv",
    "candidate.jobs",
    "candidate.applications",
    "candidate.referrals",
    "candidate.matches",
    "candidate.skills",
    "candidate.scheduling",
    "candidate.threads",
  ],
  HL_Admin: [
    "admin.home",
    "admin.pipeline",
    "admin.new-registrations",
    "admin.review",
    "admin.candidates",
    "admin.scheduling",
    "admin.jobs",
    "admin.jobs-overview",
    "admin.external-jobs",
    "admin.referrers",
    "admin.applications",
    "admin.referrals",
    "admin.search",
    "admin.skills",
    "admin.analytics",
    "admin.deletion-requests",
  ],
  Referrer: [
    "referrer.home",
    "referrer.profile",
    "referrer.jobs",
    "referrer.referrals",
    "referrer.threads",
  ],
} as const;

const contextArb: fc.Arbitrary<NavContext> = fc.record(
  {
    candidateState: fc.option(fc.constantFrom(...LIFECYCLE_STATES), {
      nil: undefined,
    }),
    referrerApproval: fc.option(fc.constantFrom(...APPROVAL_STATES), {
      nil: undefined,
    }),
    newRegistrations: fc.option(fc.nat(500), { nil: undefined }),
    externalReview: fc.option(fc.nat(500), { nil: undefined }),
  },
  { requiredKeys: [] },
);

describe("Property 1: navigation entries depend on Role only (8.1-8.6)", () => {
  it("returns exactly the Role's ordered entries; context only annotates", () => {
    fc.assert(
      fc.property(
        fc.constantFrom(...ROLES),
        contextArb,
        fc.boolean(),
        fc.boolean(),
        (role, ctx, noRecord, noProfile) => {
          const effective: NavContext = { ...ctx };
          if (noRecord) effective.candidateState = null;
          if (noProfile) effective.referrerApproval = null;
          const items = buildNav(role, effective);
          expect(items.map((item) => item.id)).toEqual([...EXPECTED[role]]);
          const others = ROLES.filter((other) => other !== role).flatMap(
            (other) => NAV_BY_ROLE[other].map((def) => def.id),
          );
          for (const item of items) expect(others).not.toContain(item.id);
          for (const [index, item] of items.entries()) {
            const def = NAV_BY_ROLE[role][index]!;
            expect(item.to).toBe(def.to);
            expect(item.labelKey).toBe(def.labelKey);
            if (def.availability === "candidateBrowsing") {
              const unavailable =
                effective.candidateState !== undefined &&
                effective.candidateState !== "Approved_Active";
              expect(Boolean(item.unavailableReasonKey)).toBe(unavailable);
            } else if (def.availability === "referrerApproved") {
              const unavailable =
                effective.referrerApproval !== undefined &&
                effective.referrerApproval !== "Approved";
              expect(Boolean(item.unavailableReasonKey)).toBe(unavailable);
            } else {
              expect(item.unavailableReasonKey).toBeUndefined();
            }
          }
        },
      ),
      { numRuns: 300 },
    );
  });

  it("has pipeline and analytics entries for HL_Admin only (8.14 as amended by admin-dashboard-and-analytics)", () => {
    for (const role of ROLES) {
      const ids = NAV_BY_ROLE[role]
        .map((def) => def.id)
        .filter((id) => /dashboard|pipeline|analytics/.test(id));
      expect(ids).toEqual(
        role === "HL_Admin" ? ["admin.pipeline", "admin.analytics"] : [],
      );
    }
  });
});

describe("Property 2: badge text (6.7)", () => {
  it("is empty for 0, the number up to 99 and 99+ above", () => {
    fc.assert(
      fc.property(fc.nat(100_000), (n) => {
        const text = formatBadge(n);
        if (n === 0) expect(text).toBeUndefined();
        else if (n <= 99) expect(text).toBe(String(n));
        else expect(text).toBe("99+");
      }),
      { numRuns: 300 },
    );
    expect(formatBadge(undefined)).toBeUndefined();
  });
});
