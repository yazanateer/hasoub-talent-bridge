import { describe, expect, it } from "vitest";

import { resolveReferralRequestsEnabled } from "./config";

describe("resolveReferralRequestsEnabled", () => {
  it("is enabled when unset", () => {
    expect(resolveReferralRequestsEnabled(undefined)).toBe(true);
  });

  it("is enabled for 'true'", () => {
    expect(resolveReferralRequestsEnabled("true")).toBe(true);
  });

  it("is disabled only for 'false'", () => {
    expect(resolveReferralRequestsEnabled("false")).toBe(false);
    expect(resolveReferralRequestsEnabled("FALSE")).toBe(true);
    expect(resolveReferralRequestsEnabled("")).toBe(true);
  });
});
