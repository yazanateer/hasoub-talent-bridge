import { describe, expect, it } from "vitest";

import { resolvePollIntervalSeconds } from "./config";

describe("resolvePollIntervalSeconds (threads 24.7)", () => {
  it.each([
    ["15", 15],
    ["5", 5],
    ["300", 300],
    [" 42 ", 42],
  ])("accepts the whole number %j", (raw, expected) => {
    expect(resolvePollIntervalSeconds(raw)).toBe(expected);
  });

  it.each([undefined, "", "4", "301", "0", "-10", "7.5", "abc", "1e2"])(
    "falls back to 15 for %j",
    (raw) => {
      expect(resolvePollIntervalSeconds(raw)).toBe(15);
    },
  );
});
