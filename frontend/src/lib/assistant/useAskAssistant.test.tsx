import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { AxiosError, type AxiosResponse } from "axios";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as assistantApi from "@/lib/assistant/assistantApi";
import { useAskAssistant } from "@/lib/assistant/useAskAssistant";
import {
  ASSISTANT_STATUS_QUERY_KEY,
  useAssistantStatus,
} from "@/lib/assistant/useAssistantStatus";

vi.mock("@/lib/assistant/assistantApi", async (importOriginal) => ({
  ...(await importOriginal<typeof assistantApi>()),
  fetchAssistantStatus: vi.fn(),
  askAssistant: vi.fn(),
}));
const api = vi.mocked(assistantApi);

const STATUS = {
  enabled: true,
  daily_limit: 20,
  question_max_chars: 500,
  remaining_today: 20,
};

function refusal(status: number, code: string): AxiosError {
  return new AxiosError("request failed", "ERR_BAD_REQUEST", undefined, {}, {
    status,
    data: { error: { code } },
  } as AxiosResponse);
}

function setup() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { queryClient, wrapper };
}

afterEach(() => vi.resetAllMocks());

describe("useAssistantStatus (ai-help-assistant 5.5, 8.2)", () => {
  it("is available when switched on, and reads the status once", async () => {
    api.fetchAssistantStatus.mockResolvedValue(STATUS);
    const { wrapper } = setup();
    const first = renderHook(() => useAssistantStatus(), { wrapper });
    expect(first.result.current.available).toBe(false); // while loading
    await waitFor(() => expect(first.result.current.available).toBe(true));
    expect(first.result.current.status).toEqual(STATUS);

    const second = renderHook(() => useAssistantStatus(), { wrapper });
    expect(second.result.current.available).toBe(true);
    expect(api.fetchAssistantStatus).toHaveBeenCalledTimes(1);
  });

  it("is not available when switched off", async () => {
    api.fetchAssistantStatus.mockResolvedValue({ ...STATUS, enabled: false });
    const { wrapper } = setup();
    const { result } = renderHook(() => useAssistantStatus(), { wrapper });
    await waitFor(() => expect(result.current.status).toBeDefined());
    expect(result.current.available).toBe(false);
  });

  it("is not available when the status cannot be read, without retrying", async () => {
    api.fetchAssistantStatus.mockRejectedValue(refusal(503, "unavailable"));
    // The library's default retries, so the hook's own setting is what counts.
    const queryClient = new QueryClient();
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useAssistantStatus(), { wrapper });
    await waitFor(() =>
      expect(
        queryClient.getQueryState(ASSISTANT_STATUS_QUERY_KEY)?.status,
      ).toBe("error"),
    );
    expect(result.current.available).toBe(false);
    expect(api.fetchAssistantStatus).toHaveBeenCalledTimes(1);
  });
});

describe("useAskAssistant (ai-help-assistant 5.1, 5.3)", () => {
  function withStatus() {
    const env = setup();
    env.queryClient.setQueryData(ASSISTANT_STATUS_QUERY_KEY, STATUS);
    return env;
  }
  const remaining = (client: QueryClient) =>
    client.getQueryData<typeof STATUS>(ASSISTANT_STATUS_QUERY_KEY);

  it("asks and keeps the remaining count from the Answer", async () => {
    const answer = {
      text: "Your status is Approved.",
      sources: [],
      grounded: true,
      remaining_today: 19,
    };
    api.askAssistant.mockResolvedValue(answer);
    const { queryClient, wrapper } = withStatus();
    const { result } = renderHook(() => useAskAssistant(), { wrapper });

    await act(() =>
      result.current.mutateAsync({ question: "Status?", language: "he" }),
    );

    expect(api.askAssistant).toHaveBeenCalledWith(
      { question: "Status?", language: "he" },
      expect.anything(),
    );
    await waitFor(() => expect(result.current.data).toEqual(answer));
    expect(remaining(queryClient)).toEqual({ ...STATUS, remaining_today: 19 });
  });

  it("sets the count to zero at the daily limit", async () => {
    api.askAssistant.mockRejectedValue(refusal(429, "daily_limit_reached"));
    const { queryClient, wrapper } = withStatus();
    const { result } = renderHook(() => useAskAssistant(), { wrapper });

    act(() => result.current.mutate({ question: "Hi", language: "en" }));

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(remaining(queryClient)?.remaining_today).toBe(0);
    expect(remaining(queryClient)?.enabled).toBe(true);
  });

  it("hides the Assistant once it answers that it is switched off", async () => {
    api.askAssistant.mockRejectedValue(refusal(404, "assistant_disabled"));
    const { queryClient, wrapper } = withStatus();
    const { result } = renderHook(() => useAskAssistant(), { wrapper });

    act(() => result.current.mutate({ question: "Hi", language: "en" }));

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(remaining(queryClient)).toEqual({ ...STATUS, enabled: false });
  });

  it("leaves the status alone when the model is unavailable", async () => {
    api.askAssistant.mockRejectedValue(refusal(503, "assistant_unavailable"));
    const { queryClient, wrapper } = withStatus();
    const { result } = renderHook(() => useAskAssistant(), { wrapper });

    act(() => result.current.mutate({ question: "Hi", language: "en" }));

    await waitFor(() => expect(result.current.isError).toBe(true));
    expect(remaining(queryClient)).toEqual(STATUS);
  });
});
