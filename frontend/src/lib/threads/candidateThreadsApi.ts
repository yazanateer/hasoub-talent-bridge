import { z } from "zod";

import { api } from "@/lib/api";
import {
  messageAdminSchema,
  messageSchema,
  type PostMessageInput,
  type StartThreadInput,
  threadCreatedSchema,
  threadPageSchema,
  threadSummarySchema,
  threadViewSchema,
} from "@/lib/threads/schemas";

/**
 * candidate-service thread endpoints behind the single public API origin
 * (threads Requirements 1 to 3). A Candidate never sends a record id: its own
 * Threads are addressed under ``/candidates/me`` (1.3). HL_Admin routes name the
 * Candidate_Record.
 */
const CANDIDATES = "/candidates";

export type CandidateThreadScope =
  { kind: "self" } | { kind: "admin"; recordId: string };

function base(scope: CandidateThreadScope): string {
  return scope.kind === "self"
    ? `${CANDIDATES}/candidates/me/threads`
    : `${CANDIDATES}/admin/candidates/${scope.recordId}/threads`;
}

export const candidateSummarySchema = threadSummarySchema;
export const candidateSummaryAdminSchema = threadSummarySchema.extend({
  candidate_record_id: z.string(),
});

const selfPage = threadPageSchema(candidateSummarySchema);
const adminPage = threadPageSchema(candidateSummaryAdminSchema);
const selfView = threadViewSchema(candidateSummarySchema, messageSchema);
const adminView = threadViewSchema(
  candidateSummaryAdminSchema,
  messageAdminSchema,
);
const selfCreated = threadCreatedSchema(candidateSummarySchema, messageSchema);
const adminCreated = threadCreatedSchema(
  candidateSummaryAdminSchema,
  messageAdminSchema,
);

export type CandidateThreadPage = z.infer<typeof selfPage>;
export type CandidateThreadView = z.infer<typeof selfView>;
export type CandidateThreadCreated = z.infer<typeof selfCreated>;

export async function listCandidateThreads(
  scope: CandidateThreadScope,
  pageToken?: string,
): Promise<CandidateThreadPage> {
  const { data } = await api.get<unknown>(base(scope), {
    params: pageToken ? { page_token: pageToken } : undefined,
  });
  return (scope.kind === "self" ? selfPage : adminPage).parse(data);
}

export async function fetchCandidateThread(
  scope: CandidateThreadScope,
  threadId: string,
  cursor?: string,
  signal?: AbortSignal,
): Promise<CandidateThreadView> {
  const { data } = await api.get<unknown>(`${base(scope)}/${threadId}`, {
    params: cursor ? { cursor } : undefined,
    signal,
  });
  return (scope.kind === "self" ? selfView : adminView).parse(data);
}

export async function startCandidateThread(
  scope: CandidateThreadScope,
  input: StartThreadInput,
): Promise<CandidateThreadCreated> {
  const { data } = await api.post<unknown>(base(scope), input);
  return (scope.kind === "self" ? selfCreated : adminCreated).parse(data);
}

export async function postCandidateMessage(
  scope: CandidateThreadScope,
  threadId: string,
  input: PostMessageInput,
) {
  const { data } = await api.post<unknown>(
    `${base(scope)}/${threadId}/messages`,
    input,
  );
  return (scope.kind === "self" ? messageSchema : messageAdminSchema).parse(
    data,
  );
}
