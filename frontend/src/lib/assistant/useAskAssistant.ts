import { useMutation, useQueryClient } from "@tanstack/react-query";

import {
  type AssistantAnswer,
  type AssistantQuestion,
  type AssistantStatus,
  askAssistant,
} from "@/lib/assistant/assistantApi";
import { assistantErrorMessage } from "@/lib/assistant/errors";
import { ASSISTANT_STATUS_QUERY_KEY } from "@/lib/assistant/useAssistantStatus";

/**
 * Asks one Question (ai-help-assistant 5.1). The Answer's remaining count, or
 * zero once the daily limit is reached, updates the stored status, so the panel
 * shows the count without reading the status again (5.3). A switched-off
 * Assistant hides the button for the rest of the session (5.5).
 */
export function useAskAssistant() {
  const client = useQueryClient();
  const setStatus = (change: Partial<AssistantStatus>) =>
    client.setQueryData<AssistantStatus>(
      ASSISTANT_STATUS_QUERY_KEY,
      (status) => (status ? { ...status, ...change } : status),
    );
  return useMutation<AssistantAnswer, unknown, AssistantQuestion>({
    mutationFn: askAssistant,
    onSuccess: (answer) => {
      setStatus({ remaining_today: answer.remaining_today });
    },
    onError: (error) => {
      const { key } = assistantErrorMessage(error);
      if (key === "assistant.errors.limitReached") {
        setStatus({ remaining_today: 0 });
      } else if (key === "assistant.errors.disabled") {
        setStatus({ enabled: false });
      }
    },
  });
}
