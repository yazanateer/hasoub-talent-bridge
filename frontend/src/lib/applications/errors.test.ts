import { describe, expect, it } from "vitest";

import {
  applicationErrorCode,
  applicationErrorKey,
  isConflict,
} from "@/lib/applications/errors";
import { safeHttpUrl } from "@/lib/applications/links";
import en from "@/i18n/en.json";
import { apiError } from "@/test/applicationFixtures";

describe("applicationErrorKey", () => {
  it.each([
    ["job_not_open", "applications.errors.jobNotOpen"],
    ["apply_not_available", "applications.errors.applyNotAvailable"],
    ["transition_not_permitted", "applications.errors.transitionNotPermitted"],
    ["not_found", "applications.errors.notFound"],
    ["dependency_unavailable", "applications.errors.dependencyUnavailable"],
    ["validation_error", "applications.errors.generic"],
    ["something_new", "applications.errors.generic"],
  ])("maps %s to %s", (code, key) => {
    expect(applicationErrorKey(apiError(409, code))).toBe(key);
    expect(applicationErrorCode(apiError(409, code))).toBe(code);
  });

  it("falls back to the generic key for a non-envelope error", () => {
    expect(applicationErrorKey(new Error("network"))).toBe(
      "applications.errors.generic",
    );
    expect(applicationErrorKey(undefined)).toBe("applications.errors.generic");
    expect(applicationErrorCode(new Error("network"))).toBeUndefined();
  });

  it("only ever returns a key that exists", () => {
    const errors = en.applications.errors as Record<string, string>;
    for (const code of [
      "job_not_open",
      "apply_not_available",
      "transition_not_permitted",
      "not_found",
      "dependency_unavailable",
      "other",
    ]) {
      const key = applicationErrorKey(apiError(400, code));
      expect(errors[key.replace("applications.errors.", "")]).toBeTruthy();
    }
  });
});

describe("isConflict", () => {
  it("is true for the two 409 codes only", () => {
    expect(isConflict(apiError(409, "transition_not_permitted"))).toBe(true);
    expect(isConflict(apiError(409, "job_not_open"))).toBe(true);
    expect(isConflict(apiError(503, "dependency_unavailable"))).toBe(false);
    expect(isConflict(new Error("x"))).toBe(false);
  });
});

describe("safeHttpUrl", () => {
  it("accepts absolute http and https links", () => {
    expect(safeHttpUrl("https://acme.example/jobs/1?ref=hl")).toBe(
      "https://acme.example/jobs/1?ref=hl",
    );
    expect(safeHttpUrl("http://acme.example/")).toBe("http://acme.example/");
  });

  it.each([
    "javascript:alert(1)",
    "data:text/html,<script>1</script>",
    "file:///etc/passwd",
    "mailto:jobs@acme.example",
    "/relative/path",
    "acme.example/jobs",
    "",
  ])("refuses %s", (link) => {
    expect(safeHttpUrl(link)).toBeNull();
  });
});
