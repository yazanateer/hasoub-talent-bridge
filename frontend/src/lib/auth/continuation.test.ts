import { describe, expect, it } from "vitest";

import { matchIntentDestination, type CvStatus } from "./continuation";

describe("matchIntentDestination", () => {
  const cases: [boolean, CvStatus, string][] = [
    [false, "confirmed", "register"],
    [false, "not_confirmed", "register"],
    [false, "unknown", "register"],
    [true, "confirmed", "matches"],
    [true, "not_confirmed", "cv"],
    [true, "unknown", "cv"],
  ];

  it.each(cases)("hasRecord=%s cv=%s -> %s", (hasRecord, cv, expected) => {
    expect(matchIntentDestination({ hasRecord, cv })).toBe(expected);
  });
});
