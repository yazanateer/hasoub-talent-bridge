import { AxiosError, type AxiosResponse } from "axios";
import { describe, expect, it } from "vitest";

import { assistantErrorMessage } from "@/lib/assistant/errors";

function refusal(status: number, error: Record<string, unknown>): AxiosError {
  return new AxiosError("request failed", "ERR_BAD_REQUEST", undefined, {}, {
    status,
    data: { error },
  } as AxiosResponse);
}

describe("assistantErrorMessage (ai-help-assistant 5.3, 5.5, 8.1)", () => {
  it("explains an empty and a too long Question without a retry", () => {
    expect(
      assistantErrorMessage(refusal(422, { code: "question_empty" })),
    ).toEqual({ key: "assistant.errors.empty", retry: false });
    expect(
      assistantErrorMessage(refusal(422, { code: "question_too_long" })),
    ).toEqual({ key: "assistant.errors.tooLong", retry: false });
  });

  it("says when the Asker can ask again after the daily limit", () => {
    const retryAfter = "2026-11-30T00:00:00+02:00";
    expect(
      assistantErrorMessage(
        refusal(429, {
          code: "daily_limit_reached",
          detail: { retry_after: retryAfter },
        }),
      ),
    ).toEqual({
      key: "assistant.errors.limitReached",
      retry: false,
      retryAfter,
    });
    expect(
      assistantErrorMessage(refusal(429, { code: "daily_limit_reached" })),
    ).toEqual({ key: "assistant.errors.limitReached", retry: false });
  });

  it("explains a switched-off Assistant", () => {
    expect(
      assistantErrorMessage(refusal(404, { code: "assistant_disabled" })),
    ).toEqual({ key: "assistant.errors.disabled", retry: false });
  });

  it.each([
    refusal(503, { code: "assistant_unavailable" }),
    refusal(503, { code: "dependency_unavailable" }),
    refusal(500, { code: "internal_error" }),
    new AxiosError("Network Error", "ERR_NETWORK"),
    new Error("boom"),
    undefined,
  ])("offers a retry for any failure and shows no code (%#)", (error) => {
    const message = assistantErrorMessage(error);
    expect(message).toEqual({
      key: "assistant.errors.unavailable",
      retry: true,
    });
  });
});
