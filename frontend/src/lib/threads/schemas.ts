import { z } from "zod";

/**
 * Shapes of the thread APIs of candidate-service and job-service (threads
 * Requirement 20). Responses are parsed, so contract drift fails loudly. The
 * HL_Admin, Candidate and Referrer views are separate schemas, as on the server:
 * only the Admin message carries an author account id.
 */

export const authorLabelSchema = z.enum(["HL", "Candidate", "Referrer"]);
export type AuthorLabel = z.infer<typeof authorLabelSchema>;

/** A Message as a Candidate or a Referrer sees it: no author identity. */
export const messageSchema = z.object({
  id: z.string(),
  position: z.number().int(),
  author_label: authorLabelSchema,
  body: z.string(),
  created_at: z.string(),
});
export type ThreadMessage = z.infer<typeof messageSchema>;

/** A Message in the Thread_Admin_View, with the author's Account_Identifier. */
export const messageAdminSchema = messageSchema.extend({
  author_account_id: z.string(),
});
export type ThreadMessageAdmin = z.infer<typeof messageAdminSchema>;

/** Either view of a Message; ``author_account_id`` is present only for an admin. */
export type AnyThreadMessage = ThreadMessage & { author_account_id?: string };

export const threadSummarySchema = z.object({
  id: z.string(),
  subject: z.string(),
  created_at: z.string(),
  last_message_at: z.string(),
  message_count: z.number().int(),
});
export type ThreadSummary = z.infer<typeof threadSummarySchema>;

export const anchorTypeSchema = z.enum(["referral_job", "referrer_account"]);
export type AnchorType = z.infer<typeof anchorTypeSchema>;

/** A Referrer_Thread summary: its anchor, never any Candidate data. */
export const referrerThreadSummarySchema = threadSummarySchema.extend({
  anchor_type: anchorTypeSchema,
  referral_job_id: z.string().nullable(),
});
export type ReferrerThreadSummary = z.infer<typeof referrerThreadSummarySchema>;

export const referrerThreadSummaryAdminSchema =
  referrerThreadSummarySchema.extend({
    referrer_account_id: z.string(),
  });
export type ReferrerThreadSummaryAdmin = z.infer<
  typeof referrerThreadSummaryAdminSchema
>;

export function threadPageSchema<T extends z.ZodTypeAny>(item: T) {
  return z.object({
    items: z.array(item),
    // Absent on the last page (Requirement 20.7).
    next_page_token: z.string().nullish(),
  });
}

/**
 * One page of a Thread's Messages. ``cursor`` names the last Message returned
 * (or echoes the request's cursor when nothing is newer) and is what a poll
 * sends next; ``next_cursor`` is present only when more Messages follow.
 */
export function threadViewSchema<
  S extends z.ZodTypeAny,
  M extends z.ZodTypeAny,
>(summary: S, message: M) {
  return z.object({
    thread: summary,
    messages: z.array(message),
    cursor: z.string().nullish(),
    next_cursor: z.string().nullish(),
  });
}

export function threadCreatedSchema<
  S extends z.ZodTypeAny,
  M extends z.ZodTypeAny,
>(summary: S, message: M) {
  return z.object({ thread: summary, message });
}

export const threadEventSchema = z.object({
  id: z.string(),
  thread_id: z.string(),
  event_type: z.enum(["Thread_Started", "Thread_Message_Posted"]),
  actor_account_id: z.string(),
  author_label: authorLabelSchema,
  created_at: z.string(),
});
export type ThreadEvent = z.infer<typeof threadEventSchema>;

/** What a start form submits. ``post_key`` makes a retried send idempotent. */
export interface StartThreadInput {
  subject: string;
  body: string;
  post_key: string;
}

export interface PostMessageInput {
  body: string;
  post_key: string;
}
