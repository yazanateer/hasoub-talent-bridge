import { AxiosError, AxiosHeaders } from "axios";
import { describe, expect, it } from "vitest";

import { conflictStatus, externalJobErrorKey } from "./errors";

function failure(status: number, error: Record<string, unknown>): AxiosError {
  return new AxiosError("failed", "ERR", undefined, undefined, {
    status,
    statusText: "",
    headers: {},
    config: { headers: new AxiosHeaders() },
    data: { error },
  });
}

describe("externalJobErrorKey (external-job-feed 17.1)", () => {
  it.each([
    ["validation_error", "externalJobs.errors.validation"],
    ["forbidden", "externalJobs.errors.forbidden"],
    ["not_found", "externalJobs.errors.not_found"],
    ["conflict", "externalJobs.errors.conflict"],
    [
      "duplicate_flag_confirmation_required",
      "externalJobs.errors.duplicate_flag_confirmation_required",
    ],
    ["ingestion_in_progress", "externalJobs.errors.ingestion_in_progress"],
    ["dependency_unavailable", "externalJobs.errors.dependency_unavailable"],
    ["something_else", "externalJobs.errors.generic"],
  ])("maps %s", (code, key) => {
    expect(externalJobErrorKey(failure(409, { code }))).toBe(key);
  });

  it("falls back for a non-HTTP error", () => {
    expect(externalJobErrorKey(new Error("x"))).toBe(
      "externalJobs.errors.generic",
    );
  });

  it("reads the status a conflict names", () => {
    expect(
      conflictStatus(
        failure(409, { code: "conflict", current_status: "Approved" }),
      ),
    ).toBe("Approved");
  });
});
