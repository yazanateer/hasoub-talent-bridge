import { z } from "zod";

/**
 * Shapes of application-service's referral-request API. Each Role has its own
 * schema, as on the server; every object is strict, so a field the server must
 * never send to that Role (for example a Referrer identity to a Candidate)
 * fails parsing instead of reaching the screen.
 */

export const REFERRAL_STATUSES = [
  "Requested",
  "Sent_To_Referrer",
  "Referred",
  "Declined",
] as const;
export const referralStatusSchema = z.enum(REFERRAL_STATUSES);
export type ReferralStatus = z.infer<typeof referralStatusSchema>;

export const TERMINAL_REFERRAL_STATUSES: readonly ReferralStatus[] = [
  "Referred",
  "Declined",
];

export const referralActorKindSchema = z.enum([
  "Candidate",
  "HL_Admin",
  "Referrer",
]);
export type ReferralActorKind = z.infer<typeof referralActorKindSchema>;

// -- Candidate --------------------------------------------------------------------

export const referralCandidateSchema = z.strictObject({
  id: z.string(),
  job_id: z.string(),
  status: referralStatusSchema,
  created_at: z.string(),
  status_changed_at: z.string(),
  job_title: z.string().nullable(),
  job_company_name: z.string().nullable(),
  job_details_available: z.boolean(),
});
export type ReferralCandidate = z.infer<typeof referralCandidateSchema>;

export const referralCandidatePageSchema = z.strictObject({
  items: z.array(referralCandidateSchema),
  next_cursor: z.string().nullable(),
  total_count: z.number().int().nonnegative(),
});
export type ReferralCandidatePage = z.infer<typeof referralCandidatePageSchema>;

export const referralHistoryCandidateSchema = z.strictObject({
  to_status: referralStatusSchema,
  actor_kind: referralActorKindSchema,
  created_at: z.string(),
});
export type ReferralHistoryCandidate = z.infer<
  typeof referralHistoryCandidateSchema
>;

// -- HL_Admin ---------------------------------------------------------------------

export const referralAdminItemSchema = z.strictObject({
  id: z.string(),
  job_id: z.string(),
  candidate_account_id: z.string(),
  status: referralStatusSchema,
  created_at: z.string(),
  status_changed_at: z.string(),
  job_title: z.string().nullable(),
  job_company_name: z.string().nullable(),
  job_details_available: z.boolean(),
  candidate_full_name: z.string().nullable(),
  candidate_details_available: z.boolean(),
});
export type ReferralAdminItem = z.infer<typeof referralAdminItemSchema>;

export const referralAdminPageSchema = z.strictObject({
  items: z.array(referralAdminItemSchema),
  next_cursor: z.string().nullable(),
  total_count: z.number().int().nonnegative(),
  requested_count: z.number().int().nonnegative(),
});
export type ReferralAdminPage = z.infer<typeof referralAdminPageSchema>;

export const referralHistoryAdminSchema = z.strictObject({
  from_status: referralStatusSchema.nullable(),
  to_status: referralStatusSchema,
  actor_account_id: z.string(),
  actor_kind: referralActorKindSchema,
  created_at: z.string(),
});
export type ReferralHistoryAdmin = z.infer<typeof referralHistoryAdminSchema>;

export const referralAdminDetailSchema = referralAdminItemSchema.extend({
  job_is_open: z.boolean().nullable(),
  job_source: z.string().nullable(),
  candidate_record_id: z.string().nullable(),
  candidate_lifecycle_state: z.string().nullable(),
  owning_referrer_account_id: z.string().nullable(),
  forwarded_at: z.string().nullable(),
  history: z.array(referralHistoryAdminSchema),
});
export type ReferralAdminDetail = z.infer<typeof referralAdminDetailSchema>;

export interface ReferralAdminFilters {
  status?: ReferralStatus;
  job_id?: string;
  candidate_account_id?: string;
  /** ISO timestamps, inclusive at both ends. */
  created_from?: string;
  created_to?: string;
}

// -- Referrer ---------------------------------------------------------------------

export const referralReferrerSchema = z.strictObject({
  id: z.string(),
  status: referralStatusSchema,
  forwarded_at: z.string(),
  job_id: z.string(),
  job_title: z.string().nullable(),
  job_company_name: z.string().nullable(),
  job_details_available: z.boolean(),
  candidate_full_name: z.string().nullable(),
  candidate_details_available: z.boolean(),
});
export type ReferralReferrer = z.infer<typeof referralReferrerSchema>;

export const referralReferrerPageSchema = z.strictObject({
  items: z.array(referralReferrerSchema),
  next_cursor: z.string().nullable(),
  total_count: z.number().int().nonnegative(),
});
export type ReferralReferrerPage = z.infer<typeof referralReferrerPageSchema>;

export type ReferralOutcome = "Referred" | "Declined";
