import { useQuery } from "@tanstack/react-query";

import {
  type AssistantStatus,
  fetchAssistantStatus,
} from "@/lib/assistant/assistantApi";

export const ASSISTANT_STATUS_QUERY_KEY = ["assistant", "status"] as const;

/**
 * The Assistant's status, read once per session (ai-help-assistant design,
 * "Feature flag"). The cache is cleared on sign-out, so the next session reads
 * it again. ``available`` is false while loading, when switched off (5.5) and
 * when the status cannot be read: the rest of the page keeps working (8.2).
 */
export function useAssistantStatus(): {
  available: boolean;
  status: AssistantStatus | undefined;
} {
  const query = useQuery({
    queryKey: ASSISTANT_STATUS_QUERY_KEY,
    queryFn: fetchAssistantStatus,
    staleTime: Infinity,
    retry: false,
  });
  return {
    available: query.data?.enabled === true,
    status: query.data,
  };
}
