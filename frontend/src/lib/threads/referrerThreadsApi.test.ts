import { afterEach, describe, expect, it, vi } from "vitest";

import { api } from "@/lib/api";
import {
  fetchReferrerThread,
  listReferrerThreads,
  listThreadEvents,
  postReferrerMessage,
  startReferrerThread,
} from "@/lib/threads/referrerThreadsApi";

const SUMMARY = {
  id: "t1",
  subject: "Hi",
  created_at: "2026-11-19T10:00:00Z",
  last_message_at: "2026-11-19T10:00:00Z",
  message_count: 1,
  anchor_type: "referral_job",
  referral_job_id: "j1",
};
const MESSAGE = {
  id: "m1",
  position: 1,
  author_label: "HL",
  body: "b",
  created_at: "2026-11-19T10:00:00Z",
};

afterEach(() => vi.restoreAllMocks());

describe("referrerThreadsApi (threads 20.1, 23.1 to 23.4)", () => {
  it("addresses each anchor on the job-service origin", async () => {
    const get = vi
      .spyOn(api, "get")
      .mockResolvedValue({ data: { items: [SUMMARY] } });
    await listReferrerThreads({ kind: "own" });
    await listReferrerThreads({ kind: "ownJob", jobId: "j1" });
    get.mockResolvedValue({
      data: { items: [{ ...SUMMARY, referrer_account_id: "a1" }] },
    });
    await listReferrerThreads({ kind: "adminAccount", accountId: "a1" });
    await listReferrerThreads({ kind: "adminJob", jobId: "j1" });
    expect(get.mock.calls.map((c) => c[0])).toEqual([
      "/jobs/referrer/threads",
      "/jobs/referrer/jobs/j1/threads",
      "/jobs/admin/referrers/a1/threads",
      "/jobs/admin/jobs/j1/threads",
    ]);
  });

  it("reads, posts and lists events with the right views", async () => {
    const get = vi.spyOn(api, "get").mockResolvedValue({
      data: { thread: SUMMARY, messages: [MESSAGE], cursor: "c1" },
    });
    const view = await fetchReferrerThread("referrer", "t1", "c0");
    expect(get.mock.calls[0]).toEqual([
      "/jobs/referrer/threads/t1",
      expect.objectContaining({ params: { cursor: "c0" } }),
    ]);
    expect(view.messages[0]).not.toHaveProperty("author_account_id");
    const post = vi.spyOn(api, "post").mockResolvedValue({
      data: { ...MESSAGE, author_account_id: "admin-1" },
    });
    const posted = await postReferrerMessage("admin", "t1", {
      body: "x",
      post_key: "k",
    });
    expect(post.mock.calls[0][0]).toBe(
      "/jobs/admin/referrer-threads/t1/messages",
    );
    expect(posted).toHaveProperty("author_account_id", "admin-1");
    post.mockResolvedValue({ data: { thread: SUMMARY, message: MESSAGE } });
    await startReferrerThread(
      { kind: "own" },
      {
        subject: "s",
        body: "b",
        post_key: "k",
      },
    );
    expect(post.mock.calls[1][0]).toBe("/jobs/referrer/threads");
    get.mockResolvedValue({ data: { items: [] } });
    await listThreadEvents("t1");
    expect(get.mock.calls[1][0]).toBe("/jobs/admin/referrer-threads/t1/events");
  });
});
