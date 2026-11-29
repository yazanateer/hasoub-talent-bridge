import { errorBody } from "@/lib/candidates/candidatesApi";

/** How the panel explains a refused or failed Question, in plain words (8.1). */
export interface AssistantErrorMessage {
  key: string;
  /** Whether sending the same Question again may work: shows the retry control. */
  retry: boolean;
  /** When the daily allowance renews (ISO date-time), for the limit message (5.3). */
  retryAfter?: string;
}

const UNAVAILABLE: AssistantErrorMessage = {
  key: "assistant.errors.unavailable",
  retry: true,
};

/**
 * The i18n key for a failed Question (ai-help-assistant 5.3, 5.5, 8.1). No code
 * or technical text reaches the Asker: anything unknown, a network failure
 * included, reads as "not available right now, try again".
 */
export function assistantErrorMessage(error: unknown): AssistantErrorMessage {
  const body = errorBody(error) as
    { code?: string; detail?: { retry_after?: unknown } } | undefined;
  switch (body?.code) {
    case "question_empty":
      return { key: "assistant.errors.empty", retry: false };
    case "question_too_long":
      return { key: "assistant.errors.tooLong", retry: false };
    case "daily_limit_reached": {
      const retryAfter = body.detail?.retry_after;
      return {
        key: "assistant.errors.limitReached",
        retry: false,
        ...(typeof retryAfter === "string" ? { retryAfter } : {}),
      };
    }
    case "assistant_disabled":
      return { key: "assistant.errors.disabled", retry: false };
    default:
      return UNAVAILABLE;
  }
}
