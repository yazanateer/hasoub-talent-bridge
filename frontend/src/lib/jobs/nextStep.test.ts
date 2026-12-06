import { describe, expect, it } from "vitest";

import { LIFECYCLE_STATES } from "@/lib/candidates/candidatesApi";
import { nextStep } from "./nextStep";

describe("nextStep", () => {
  it("returns register when there is no record, whatever else is set", () => {
    for (const lifecycle of [null, ...LIFECYCLE_STATES]) {
      for (const cvConfirmed of [true, false]) {
        expect(nextStep({ hasRecord: false, cvConfirmed, lifecycle })).toBe(
          "register",
        );
      }
    }
  });

  it("returns cv for every lifecycle state when the CV is not confirmed", () => {
    for (const lifecycle of LIFECYCLE_STATES) {
      expect(nextStep({ hasRecord: true, cvConfirmed: false, lifecycle })).toBe(
        "cv",
      );
    }
  });

  it.each([
    ["Registered", "scheduling"],
    ["Under_Review", "scheduling"],
    ["One_on_One_Scheduled", "wait"],
    ["Approved_Active", "wait"],
    ["Placed", "wait"],
    ["Declined", "wait"],
  ] as const)(
    "with a record and confirmed CV, %s -> %s",
    (lifecycle, expected) => {
      expect(nextStep({ hasRecord: true, cvConfirmed: true, lifecycle })).toBe(
        expected,
      );
    },
  );

  it("falls back to wait for a record with a null lifecycle and confirmed CV", () => {
    expect(
      nextStep({ hasRecord: true, cvConfirmed: true, lifecycle: null }),
    ).toBe("wait");
  });
});
