import {
  act,
  fireEvent,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { AxiosError, AxiosHeaders } from "axios";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { MessageList } from "@/components/threads/MessageList";
import { ThreadList } from "@/components/threads/ThreadList";
import { ThreadReplyForm } from "@/components/threads/ThreadReplyForm";
import { ThreadStartForm } from "@/components/threads/ThreadStartForm";
import i18n from "@/i18n";
import type { AnyThreadMessage } from "@/lib/threads/schemas";
import { appendNew, useThreadPolling } from "@/lib/threads/useThreadPolling";
import { renderWithProviders } from "@/test/renderWithProviders";

function message(position: number, body: string, extra = {}): AnyThreadMessage {
  return {
    id: `m${position}`,
    position,
    author_label: "HL",
    body,
    created_at: "2026-11-19T10:00:00Z",
    ...extra,
  };
}

function httpError(status: number): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError("x", "ERR", { headers }, null, {
    status,
    statusText: "",
    headers,
    config: { headers },
    data: {},
  });
}

beforeEach(async () => {
  await i18n.changeLanguage("en");
});

describe("MessageList (threads 24.3, 24.9)", () => {
  it("renders markup literally, keeps line breaks and lets each body pick its direction", () => {
    renderWithProviders(
      <MessageList
        messages={[
          message(1, "<img src=x onerror=alert(1)>\nline two"),
          message(2, "مرحبا", { author_label: "Candidate" }),
          message(3, "שלום and hello", { author_account_id: "acc-9" }),
        ]}
      />,
    );
    const bodies = screen.getAllByTestId("message-body");
    expect(bodies[0].textContent).toBe(
      "<img src=x onerror=alert(1)>\nline two",
    );
    expect(document.querySelector("img")).toBeNull();
    expect(bodies.every((b) => b.getAttribute("dir") === "auto")).toBe(true);
    expect(bodies[0]).toHaveClass("whitespace-pre-wrap");
    expect(screen.getByText("Candidate")).toBeInTheDocument();
    // The author id appears only where the Admin view supplied one.
    expect(screen.getAllByTestId("message-author-id")).toHaveLength(1);
  });

  it("uses the localized Author_Label in Arabic and Hebrew", async () => {
    await act(() => i18n.changeLanguage("ar"));
    renderWithProviders(
      <MessageList
        messages={[message(1, "x", { author_label: "Referrer" })]}
      />,
    );
    expect(screen.getByText("المُحيل")).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
    await act(() => i18n.changeLanguage("he"));
    expect(screen.getByText("ממליץ/ה")).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
  });
});

describe("ThreadList (threads 21.1)", () => {
  it("keeps the server order and shows count and subject", () => {
    renderWithProviders(
      <ThreadList
        threads={[
          {
            id: "b",
            subject: "Newer",
            created_at: "2026-11-01T00:00:00Z",
            last_message_at: "2026-11-19T00:00:00Z",
            message_count: 4,
          },
          {
            id: "a",
            subject: "Older",
            created_at: "2026-11-01T00:00:00Z",
            last_message_at: "2026-11-02T00:00:00Z",
            message_count: 1,
          },
        ]}
        isLoading={false}
        isError={false}
        onRetry={() => {}}
        threadPath={(id) => `/t/${id}`}
      />,
    );
    const items = screen.getAllByTestId("thread-summary");
    expect(items.map((i) => i.textContent)).toEqual([
      expect.stringContaining("Newer"),
      expect.stringContaining("Older"),
    ]);
    expect(screen.getByText("Messages: 4")).toBeInTheDocument();
  });

  it("shows the empty state with the start action only when allowed", () => {
    const onStart = vi.fn();
    const { rerender } = renderWithProviders(
      <ThreadList
        threads={[]}
        isLoading={false}
        isError={false}
        onRetry={() => {}}
        threadPath={(id) => id}
        onStart={onStart}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Start a thread" }));
    expect(onStart).toHaveBeenCalled();
    rerender(
      <ThreadList
        threads={[]}
        isLoading={false}
        isError={false}
        onRetry={() => {}}
        threadPath={(id) => id}
      />,
    );
    expect(screen.queryByRole("button", { name: "Start a thread" })).toBeNull();
  });
});

describe("thread forms (threads 21.3, 21.4, 21.7, 21.11)", () => {
  it("rejects an empty, whitespace-only or over-long body without sending", async () => {
    const onSubmit = vi.fn();
    renderWithProviders(<ThreadReplyForm id="r" onSubmit={onSubmit} />);
    const box = screen.getByLabelText("Reply");
    for (const value of ["", "   \n  ", "x".repeat(5001)]) {
      fireEvent.change(box, { target: { value } });
      fireEvent.click(screen.getByRole("button", { name: "Send" }));
      await screen.findByText(/Enter a message|at most 5000/);
    }
    expect(onSubmit).not.toHaveBeenCalled();
  });

  it("disables send in flight, keeps text on failure, reuses the Post_Key for unchanged text", async () => {
    const keys: string[] = [];
    let reject: (e: unknown) => void = () => {};
    const onSubmit = vi.fn(
      (input: { post_key: string }) =>
        new Promise((_, r) => {
          keys.push(input.post_key);
          reject = r;
        }),
    );
    renderWithProviders(<ThreadReplyForm id="r" onSubmit={onSubmit} />);
    fireEvent.change(screen.getByLabelText("Reply"), {
      target: { value: "hello" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    const sending = await screen.findByRole("button", { name: "Sending…" });
    expect(sending).toBeDisabled();
    fireEvent.click(sending);
    await act(async () => reject(new Error("boom")));
    expect(onSubmit).toHaveBeenCalledTimes(1);
    expect(screen.getByLabelText("Reply")).toHaveValue("hello");
    fireEvent.click(await screen.findByRole("button", { name: "Send" }));
    await waitFor(() => expect(keys).toHaveLength(2));
    expect(keys[1]).toBe(keys[0]);
    await act(async () => reject(new Error("boom")));
    fireEvent.change(screen.getByLabelText("Reply"), {
      target: { value: "changed" },
    });
    fireEvent.click(await screen.findByRole("button", { name: "Send" }));
    await waitFor(() => expect(keys).toHaveLength(3));
    expect(keys[2]).not.toBe(keys[0]);
  });

  it("validates subject and body before starting, and clears on success", async () => {
    const onSubmit = vi.fn().mockResolvedValue(undefined);
    renderWithProviders(
      <ThreadStartForm id="s" onSubmit={onSubmit} candidateNotice />,
    );
    expect(screen.getByTestId("candidate-visible-notice")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Subject"), {
      target: { value: "x".repeat(201) },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    expect(
      await screen.findByText("The subject can be at most 200 characters."),
    ).toBeInTheDocument();
    expect(screen.getByText("Enter a message.")).toBeInTheDocument();
    expect(onSubmit).not.toHaveBeenCalled();
    fireEvent.change(screen.getByLabelText("Subject"), {
      target: { value: "  Hi  " },
    });
    fireEvent.change(screen.getByLabelText("Message"), {
      target: { value: " Body " },
    });
    fireEvent.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(onSubmit).toHaveBeenCalledTimes(1));
    expect(onSubmit.mock.calls[0][0]).toMatchObject({
      subject: "Hi",
      body: "Body",
    });
    await waitFor(() =>
      expect(screen.getByLabelText("Subject")).toHaveValue(""),
    );
  });
});

describe("useThreadPolling (threads 21.5, 21.6, 21.10)", () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it("polls after the cursor each interval and stops when closed", async () => {
    const fetchAfter = vi
      .fn()
      .mockResolvedValue({ messages: [], cursor: "c1" });
    const onResult = vi.fn();
    const { rerender } = renderHook(
      ({ enabled }) =>
        useThreadPolling({
          enabled,
          cursor: "c1",
          fetchAfter,
          onResult,
          intervalMs: 15_000,
        }),
      { initialProps: { enabled: true } },
    );
    expect(fetchAfter).not.toHaveBeenCalled();
    await act(() => vi.advanceTimersByTimeAsync(15_000));
    expect(fetchAfter).toHaveBeenCalledTimes(1);
    expect(fetchAfter.mock.calls[0][0]).toBe("c1");
    await act(() => vi.advanceTimersByTimeAsync(15_000));
    expect(fetchAfter).toHaveBeenCalledTimes(2);
    rerender({ enabled: false });
    await act(() => vi.advanceTimersByTimeAsync(60_000));
    expect(fetchAfter).toHaveBeenCalledTimes(2);
  });

  it("aborts the request in flight on unmount", async () => {
    let signal: AbortSignal | undefined;
    const fetchAfter = vi.fn((_: string, s: AbortSignal) => {
      signal = s;
      return new Promise<never>(() => {});
    });
    const { unmount } = renderHook(() =>
      useThreadPolling({
        enabled: true,
        cursor: "c",
        fetchAfter,
        onResult: vi.fn(),
        intervalMs: 1000,
      }),
    );
    await act(() => vi.advanceTimersByTimeAsync(1000));
    unmount();
    expect(signal?.aborted).toBe(true);
  });

  it("reports a failed poll and retries; stops for good on 403", async () => {
    const fetchAfter = vi
      .fn()
      .mockRejectedValueOnce(httpError(503))
      .mockResolvedValueOnce({ messages: [], cursor: "c" })
      .mockRejectedValueOnce(httpError(403));
    const { result } = renderHook(() =>
      useThreadPolling({
        enabled: true,
        cursor: "c",
        fetchAfter,
        onResult: vi.fn(),
        intervalMs: 1000,
      }),
    );
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(result.current.pollFailed).toBe(true);
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect(result.current.pollFailed).toBe(false);
    await act(() => vi.advanceTimersByTimeAsync(1000));
    await act(() => vi.advanceTimersByTimeAsync(5000));
    expect(fetchAfter).toHaveBeenCalledTimes(3);
  });

  it("appends only Messages not yet displayed", () => {
    const shown = [message(1, "a"), message(2, "b")];
    expect(
      appendNew(shown, [message(2, "b"), message(3, "c")]).map(
        (m) => m.position,
      ),
    ).toEqual([1, 2, 3]);
  });
});
