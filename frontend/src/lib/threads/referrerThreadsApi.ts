import { z } from "zod";

import { api } from "@/lib/api";
import {
  messageAdminSchema,
  messageSchema,
  type PostMessageInput,
  referrerThreadSummaryAdminSchema,
  referrerThreadSummarySchema,
  type StartThreadInput,
  threadCreatedSchema,
  threadEventSchema,
  threadPageSchema,
  threadViewSchema,
} from "@/lib/threads/schemas";

/**
 * job-service thread endpoints behind the single public API origin (threads
 * Requirements 6 to 9, 13). A Referrer addresses only their own Account (no id)
 * or their own Referral_Job; HL addresses a Referrer Account or any Referral_Job.
 */
const JOBS = "/jobs";

/** Where a Thread list or a new Thread is anchored. */
export type ReferrerThreadAnchor =
  | { kind: "own" }
  | { kind: "ownJob"; jobId: string }
  | { kind: "adminAccount"; accountId: string }
  | { kind: "adminJob"; jobId: string };

/** Who reads one Thread: the owning Referrer or HL. */
export type ReferrerThreadViewer = "referrer" | "admin";

function anchorPath(anchor: ReferrerThreadAnchor): string {
  switch (anchor.kind) {
    case "own":
      return `${JOBS}/referrer/threads`;
    case "ownJob":
      return `${JOBS}/referrer/jobs/${anchor.jobId}/threads`;
    case "adminAccount":
      return `${JOBS}/admin/referrers/${anchor.accountId}/threads`;
    case "adminJob":
      return `${JOBS}/admin/jobs/${anchor.jobId}/threads`;
  }
}

function threadPath(viewer: ReferrerThreadViewer, threadId: string): string {
  return viewer === "referrer"
    ? `${JOBS}/referrer/threads/${threadId}`
    : `${JOBS}/admin/referrer-threads/${threadId}`;
}

function isAdmin(anchor: ReferrerThreadAnchor): boolean {
  return anchor.kind === "adminAccount" || anchor.kind === "adminJob";
}

const referrerPage = threadPageSchema(referrerThreadSummarySchema);
const adminPage = threadPageSchema(referrerThreadSummaryAdminSchema);
const referrerView = threadViewSchema(
  referrerThreadSummarySchema,
  messageSchema,
);
const adminView = threadViewSchema(
  referrerThreadSummaryAdminSchema,
  messageAdminSchema,
);
const referrerCreated = threadCreatedSchema(
  referrerThreadSummarySchema,
  messageSchema,
);
const adminCreated = threadCreatedSchema(
  referrerThreadSummaryAdminSchema,
  messageAdminSchema,
);
const eventPage = threadPageSchema(threadEventSchema);

export type ReferrerThreadPage = z.infer<typeof referrerPage>;
export type ReferrerThreadView = z.infer<typeof referrerView>;
export type ReferrerThreadCreated = z.infer<typeof referrerCreated>;
export type ThreadEventPage = z.infer<typeof eventPage>;

export async function listReferrerThreads(
  anchor: ReferrerThreadAnchor,
  pageToken?: string,
): Promise<ReferrerThreadPage> {
  const { data } = await api.get<unknown>(anchorPath(anchor), {
    params: pageToken ? { page_token: pageToken } : undefined,
  });
  return (isAdmin(anchor) ? adminPage : referrerPage).parse(data);
}

export async function startReferrerThread(
  anchor: ReferrerThreadAnchor,
  input: StartThreadInput,
): Promise<ReferrerThreadCreated> {
  const { data } = await api.post<unknown>(anchorPath(anchor), input);
  return (isAdmin(anchor) ? adminCreated : referrerCreated).parse(data);
}

export async function fetchReferrerThread(
  viewer: ReferrerThreadViewer,
  threadId: string,
  cursor?: string,
  signal?: AbortSignal,
): Promise<ReferrerThreadView> {
  const { data } = await api.get<unknown>(threadPath(viewer, threadId), {
    params: cursor ? { cursor } : undefined,
    signal,
  });
  return (viewer === "admin" ? adminView : referrerView).parse(data);
}

export async function postReferrerMessage(
  viewer: ReferrerThreadViewer,
  threadId: string,
  input: PostMessageInput,
) {
  const { data } = await api.post<unknown>(
    `${threadPath(viewer, threadId)}/messages`,
    input,
  );
  return (viewer === "admin" ? messageAdminSchema : messageSchema).parse(data);
}

/** HL only: the Thread_Event log (13.5). */
export async function listThreadEvents(
  threadId: string,
  pageToken?: string,
): Promise<ThreadEventPage> {
  const { data } = await api.get<unknown>(
    `${JOBS}/admin/referrer-threads/${threadId}/events`,
    { params: pageToken ? { page_token: pageToken } : undefined },
  );
  return eventPage.parse(data);
}
