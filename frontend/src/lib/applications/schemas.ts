import { z } from "zod";

/**
 * Shapes of application-service's public API (applications-external-flow).
 * Responses are parsed, so a contract drift fails loudly instead of rendering
 * undefined. The Candidate and HL_Admin representations are separate schemas,
 * as they are on the server.
 */

export const APPLICATION_STATUSES = [
  "Interested",
  "Submitted",
  "Interviewing",
  "Offer",
  "Hired",
  "Rejected",
  "Withdrawn",
  "Declined_By_Candidate",
  "Stale",
] as const;
export const applicationStatusSchema = z.enum(APPLICATION_STATUSES);
export type ApplicationStatus = z.infer<typeof applicationStatusSchema>;

/** Statuses a person can request; ``Stale`` is set only by the system. */
export const REQUESTABLE_STATUSES = APPLICATION_STATUSES.filter(
  (status) => status !== "Stale",
);

export const actorKindSchema = z.enum(["Candidate", "HL_Admin", "System"]);
export type ActorKind = z.infer<typeof actorKindSchema>;

export const placementStatusSchema = z.enum([
  "Pending",
  "Succeeded",
  "Conflict",
]);
export type PlacementStatus = z.infer<typeof placementStatusSchema>;

export const jobSummarySchema = z.object({
  title: z.string(),
  company_name: z.string(),
  is_open: z.boolean(),
  application_link: z.string(),
});
export type JobSummary = z.infer<typeof jobSummarySchema>;

// -- Candidate representation ---------------------------------------------------

export const applicationCandidateSchema = z.object({
  id: z.string(),
  job_id: z.string(),
  status: applicationStatusSchema,
  created_at: z.string(),
  status_changed_at: z.string(),
  allowed_statuses: z.array(applicationStatusSchema),
  job: jobSummarySchema.nullable(),
  job_details_available: z.boolean(),
});
export type ApplicationCandidate = z.infer<typeof applicationCandidateSchema>;

export const applyResultSchema = z.object({
  application: applicationCandidateSchema,
  application_link: z.string(),
  job_is_open: z.boolean(),
  created: z.boolean(),
});
export type ApplyResult = z.infer<typeof applyResultSchema>;

export const candidatePageSchema = z.object({
  items: z.array(applicationCandidateSchema),
  next_cursor: z.string().nullable(),
});
export type CandidateApplicationPage = z.infer<typeof candidatePageSchema>;

// -- HL_Admin representation ----------------------------------------------------

export const candidateSummarySchema = z.object({
  record_id: z.string(),
  full_name: z.string(),
  lifecycle_state: z.string(),
});

export const applicationAdminItemSchema = z.object({
  id: z.string(),
  job_id: z.string(),
  candidate_account_id: z.string(),
  status: applicationStatusSchema,
  needs_attention: z.boolean(),
  created_at: z.string(),
  status_changed_at: z.string(),
  submission_marker_at: z.string().nullable(),
  job: jobSummarySchema.nullable(),
  job_details_available: z.boolean(),
  candidate: candidateSummarySchema.nullable(),
  candidate_details_available: z.boolean(),
});
export type ApplicationAdminItem = z.infer<typeof applicationAdminItemSchema>;

export const adminPageSchema = z.object({
  items: z.array(applicationAdminItemSchema),
  next_cursor: z.string().nullable(),
  active_count: z.number().int().nonnegative(),
});
export type AdminApplicationPage = z.infer<typeof adminPageSchema>;

export const timelineAdminSchema = z.object({
  from_status: applicationStatusSchema.nullable(),
  to_status: applicationStatusSchema,
  actor_id: z.string(),
  actor_kind: actorKindSchema,
  is_override: z.boolean(),
  created_at: z.string(),
});
export type TimelineAdminEntry = z.infer<typeof timelineAdminSchema>;

export const applicationAdminDetailSchema = applicationAdminItemSchema.extend({
  placement_status: placementStatusSchema.nullable(),
  timeline: z.array(timelineAdminSchema),
});
export type ApplicationAdminDetail = z.infer<
  typeof applicationAdminDetailSchema
>;

export interface AdminApplicationFilters {
  status?: ApplicationStatus;
  job_id?: string;
  needs_attention?: boolean;
}
