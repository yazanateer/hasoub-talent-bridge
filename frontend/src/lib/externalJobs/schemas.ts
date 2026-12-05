import { z } from "zod";

import {
  PROVIDERS,
  REJECTION_REASONS,
} from "@/lib/externalJobs/externalJobsApi";

// Mirrors job-service's bounds; the server re-validates and stays the authority.
const INVALID = "externalJobs.errors.validation";
const REQUIRED = "externalJobs.form.required";
export const NOTE_MAX = 2000;

export const companySchema = z.object({
  display_name: z.string().trim().min(1, REQUIRED).max(200, INVALID),
});
export type CompanyForm = z.infer<typeof companySchema>;

export const sourceSchema = z.object({
  provider: z.enum(PROVIDERS, { message: REQUIRED }),
  source_identifier: z.string().trim().min(1, REQUIRED).max(500, INVALID),
});
export type SourceForm = z.infer<typeof sourceSchema>;

/** The basis for reading a Source: required and non-blank (2.2, 23.3). */
export const approvalSchema = z.object({
  note: z.string().trim().min(1, REQUIRED).max(NOTE_MAX, INVALID),
});
export type ApprovalForm = z.infer<typeof approvalSchema>;

/** A rejection needs a reason code; the note is optional (24.6). */
export const rejectSchema = z.object({
  reason_code: z.enum(REJECTION_REASONS, { message: REQUIRED }),
  note: z.string().trim().max(NOTE_MAX, INVALID),
});
export type RejectForm = z.infer<typeof rejectSchema>;
