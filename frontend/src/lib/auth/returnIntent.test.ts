import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  INTENT_STORAGE_KEY,
  clearIntent,
  peekIntent,
  rememberReturnTarget,
  type Intent,
} from "@/lib/auth/returnIntent";
import {
  RETURN_STORAGE_KEY,
  suppressReturnLocation,
} from "@/lib/auth/returnLocation";

const JOB = "/candidate/jobs/abc-123";
const CV = "/candidate/cv";

function stored(): [string | null, string | null] {
  return [
    window.sessionStorage.getItem(RETURN_STORAGE_KEY),
    window.sessionStorage.getItem(INTENT_STORAGE_KEY),
  ];
}

beforeEach(() => {
  window.sessionStorage.clear();
  suppressReturnLocation(false);
  vi.restoreAllMocks();
});

describe("rememberReturnTarget", () => {
  it("stores the path and the Intent together", () => {
    rememberReturnTarget(CV, "match_my_cv");
    expect(window.sessionStorage.getItem(RETURN_STORAGE_KEY)).toBe(CV);
    expect(peekIntent(CV)).toBe("match_my_cv");
  });

  it("stores nothing for an unknown Intent", () => {
    rememberReturnTarget(CV, "delete_everything" as Intent);
    expect(stored()).toEqual([null, null]);
  });

  it("stores nothing when the path is not on the allow-list for the Intent", () => {
    rememberReturnTarget(JOB, "match_my_cv");
    rememberReturnTarget(CV, "request_referral");
    rememberReturnTarget("/candidate/jobs/", "request_referral");
    rememberReturnTarget(`${JOB}?x=1`, "request_referral");
    expect(stored()).toEqual([null, null]);
  });

  it.each([
    ["scheme", "https://evil.example/candidate/cv"],
    ["javascript scheme", "javascript:alert(1)"],
    ["protocol-relative", "//evil.example"],
    ["slash backslash", "/\\evil.example"],
    ["control character", "/candidate/cv\n"],
    ["over 2048 characters", `/candidate/jobs/${"a".repeat(2048)}`],
    ["authentication screen", "/sign-in"],
  ])("stores nothing for an unsafe path (%s)", (_name, path) => {
    rememberReturnTarget(path, "request_referral");
    rememberReturnTarget(path, "match_my_cv");
    expect(stored()).toEqual([null, null]);
  });

  it("replaces the first pair with a second action", () => {
    rememberReturnTarget(CV, "match_my_cv");
    rememberReturnTarget(JOB, "request_referral");
    expect(stored()[0]).toBe(JOB);
    expect(peekIntent(CV)).toBeNull();
    expect(peekIntent(JOB)).toBe("request_referral");
  });

  it("does not throw when storage throws", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("denied");
    });
    expect(() => rememberReturnTarget(CV, "match_my_cv")).not.toThrow();
  });
});

describe("peekIntent", () => {
  it("returns the Intent only for its own path and does not clear it", () => {
    rememberReturnTarget(JOB, "request_referral");
    expect(peekIntent("/candidate/jobs/other")).toBeNull();
    expect(peekIntent(JOB)).toBe("request_referral");
    expect(peekIntent(JOB)).toBe("request_referral");
  });

  it("discards unreadable JSON", () => {
    window.sessionStorage.setItem(INTENT_STORAGE_KEY, "{not json");
    expect(peekIntent(CV)).toBeNull();
    expect(window.sessionStorage.getItem(INTENT_STORAGE_KEY)).toBeNull();
  });

  it("discards a stored pair that is off the allow-list", () => {
    window.sessionStorage.setItem(
      INTENT_STORAGE_KEY,
      JSON.stringify({ intent: "match_my_cv", path: "/admin" }),
    );
    expect(peekIntent("/admin")).toBeNull();
    expect(window.sessionStorage.getItem(INTENT_STORAGE_KEY)).toBeNull();
  });

  it("returns null when storage throws", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("denied");
    });
    expect(peekIntent(CV)).toBeNull();
  });
});

describe("clearing", () => {
  it("clearIntent removes the Intent", () => {
    rememberReturnTarget(CV, "match_my_cv");
    clearIntent();
    expect(peekIntent(CV)).toBeNull();
    expect(window.sessionStorage.getItem(INTENT_STORAGE_KEY)).toBeNull();
  });

  it("sign-out empties both keys", () => {
    rememberReturnTarget(CV, "match_my_cv");
    suppressReturnLocation(true);
    expect(stored()).toEqual([null, null]);
  });

  it("clearIntent does not throw when storage throws", () => {
    vi.spyOn(Storage.prototype, "removeItem").mockImplementation(() => {
      throw new Error("denied");
    });
    expect(() => clearIntent()).not.toThrow();
  });
});
