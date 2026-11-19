import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";
import {
  fetchCandidateThread,
  listCandidateThreads,
  postCandidateMessage,
  startCandidateThread,
} from "@/lib/threads/candidateThreadsApi";
import {
  useCandidateThread,
  useCandidateThreads,
} from "@/lib/threads/useCandidateThreads";

const SUMMARY = {
  id: "t1",
  subject: "Hi",
  created_at: "2026-11-19T10:00:00Z",
  last_message_at: "2026-11-19T10:00:00Z",
  message_count: 3,
};

function msg(position: number) {
  return {
    id: `m${position}`,
    position,
    author_label: "HL" as const,
    body: `b${position}`,
    created_at: "2026-11-19T10:00:00Z",
  };
}

function wrapper() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
}

afterEach(() => vi.restoreAllMocks());

describe("candidateThreadsApi (threads 1.3, 20.1)", () => {
  it("addresses the Candidate's own threads without a record id", async () => {
    const get = vi
      .spyOn(api, "get")
      .mockResolvedValue({ data: { items: [SUMMARY] } });
    await listCandidateThreads({ kind: "self" });
    expect(get.mock.calls[0][0]).toBe("/candidates/candidates/me/threads");
    await listCandidateThreads({ kind: "admin", recordId: "r1" }).catch(
      () => undefined,
    );
    expect(get.mock.calls[1][0]).toBe(
      "/candidates/admin/candidates/r1/threads",
    );
  });

  it("sends the cursor when polling and the Post_Key when posting", async () => {
    const get = vi.spyOn(api, "get").mockResolvedValue({
      data: { thread: SUMMARY, messages: [], cursor: "c9" },
    });
    await fetchCandidateThread({ kind: "self" }, "t1", "c9");
    expect(get.mock.calls[0][1]).toMatchObject({ params: { cursor: "c9" } });
    const post = vi.spyOn(api, "post").mockResolvedValue({ data: msg(4) });
    await postCandidateMessage({ kind: "self" }, "t1", {
      body: "x",
      post_key: "k",
    });
    expect(post.mock.calls[0]).toEqual([
      "/candidates/candidates/me/threads/t1/messages",
      { body: "x", post_key: "k" },
    ]);
    post.mockResolvedValue({ data: { thread: SUMMARY, message: msg(1) } });
    await startCandidateThread(
      { kind: "self" },
      {
        subject: "s",
        body: "b",
        post_key: "k",
      },
    );
    expect(post.mock.calls[1][1]).not.toHaveProperty("candidate_record_id");
  });

  it("rejects a Candidate response carrying an unexpected shape", async () => {
    vi.spyOn(api, "get").mockResolvedValue({ data: { nope: true } });
    await expect(listCandidateThreads({ kind: "self" })).rejects.toThrow();
  });
});

describe("useCandidateThreads / useCandidateThread (threads 21.1, 21.2, 21.11)", () => {
  it("lists threads in server order", async () => {
    vi.spyOn(api, "get").mockResolvedValue({
      data: { items: [SUMMARY, { ...SUMMARY, id: "t0" }] },
    });
    const { result } = renderHook(() => useCandidateThreads({ kind: "self" }), {
      wrapper: wrapper(),
    });
    await waitFor(() =>
      expect(result.current.threads?.map((t) => t.id)).toEqual(["t1", "t0"]),
    );
  });

  it("loads every page for a Candidate and appends a posted message once", async () => {
    vi.spyOn(api, "get")
      .mockResolvedValueOnce({
        data: {
          thread: SUMMARY,
          messages: [msg(1), msg(2)],
          cursor: "c2",
          next_cursor: "c2",
        },
      })
      .mockResolvedValueOnce({
        data: {
          thread: SUMMARY,
          messages: [msg(3)],
          cursor: "c3",
          next_cursor: null,
        },
      });
    const { result } = renderHook(
      () => useCandidateThread({ kind: "self" }, "t1"),
      { wrapper: wrapper() },
    );
    await waitFor(() =>
      expect(result.current.messages.map((m) => m.position)).toEqual([1, 2, 3]),
    );
    act(() => result.current.addPosted(msg(4)));
    await waitFor(() =>
      expect(result.current.messages.map((m) => m.position)).toEqual([
        1, 2, 3, 4,
      ]),
    );
    act(() => result.current.addPosted(msg(4)));
    await new Promise((resolve) => setTimeout(resolve, 10));
    expect(result.current.messages.map((m) => m.position)).toEqual([
      1, 2, 3, 4,
    ]);
  });
});
