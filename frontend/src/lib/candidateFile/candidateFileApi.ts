import { isAxiosError } from "axios";

import { API_ORIGIN, api } from "@/lib/api";
import type { CandidateRecordAdmin } from "@/lib/candidates/adminApi";
import type {
  CandidateRecord,
  LifecycleState,
} from "@/lib/candidates/candidatesApi";
import type { CvDocument, CvVersion, ParseStatus } from "@/lib/cv/cvApi";

/** candidate-service behind the single public API origin. */
const CANDIDATES = "/candidates";
const ADMIN = `${CANDIDATES}/admin`;
const ME = `${CANDIDATES}/candidates/me`;

export const NOTE_TIERS = ["AI_Usable", "Human_Only"] as const;
export type NoteTier = (typeof NOTE_TIERS)[number];

export const VIEW_TYPES = [
  "file",
  "timeline",
  "notes",
  "cv",
  "cv_original_file",
  // threads: an HL read of Candidate_Thread Messages (threads 5.3).
  "threads",
] as const;
export type ViewType = (typeof VIEW_TYPES)[number];

export const DELETION_STATUSES = [
  "Requested",
  "Erasing",
  "Completed",
  "Completed_Pending_Downstream",
  "Cancelled",
] as const;
export type DeletionStatus = (typeof DELETION_STATUSES)[number];

/** AdminNoteOut. HL_Admin only. */
export interface AdminNote {
  id: string;
  record_id: string;
  tier: NoteTier;
  body: string;
  author_identifier: string;
  created_at: string;
  updated_at: string;
}

/** TimelineEntrySelf: allow-listed entries only, no actor, no detail. */
export interface TimelineEntrySelf {
  event_type: string;
  from_state: LifecycleState | null;
  to_state: LifecycleState | null;
  from_parse_status?: ParseStatus | null;
  to_parse_status?: ParseStatus | null;
  created_at: string;
}

/** TimelineEntryAdmin. */
export interface TimelineEntryAdmin extends TimelineEntrySelf {
  id: string;
  seq: number;
  record_id: string;
  actor_id: string;
  detail: Record<string, unknown> | null;
}

/** CandidateFileCvVersionAdmin. */
export interface CvVersionAdmin extends CvVersion {
  document_id: string;
  attempt: number;
  created_at: string;
  file_available: boolean;
}

export interface CandidateFileCvAdmin {
  current_version_id: string | null;
  current_facts: Record<string, string> | null;
  current_facts_version_id: string | null;
  versions: CvVersionAdmin[];
}

export interface DeletionRequestSelf {
  status: DeletionStatus;
  requested_at: string;
  updated_at: string;
}

export interface DeletionRequestAdmin {
  id: string;
  record_id: string;
  status: DeletionStatus;
  requested_at: string;
  updated_at: string;
  fulfilled_by: string | null;
  completed_at: string | null;
  last_error_code: string | null;
}

/**
 * The HL_Admin file. Deliberately unrelated to CandidateFileSelf, so a Candidate
 * page cannot reference notes or audit data at compile time.
 */
export interface CandidateFileAdmin {
  record: CandidateRecordAdmin;
  cv: CandidateFileCvAdmin;
  notes: AdminNote[];
  timeline: TimelineEntryAdmin[];
  deletion_request: DeletionRequestAdmin | null;
}

/** The Candidate's own file: no notes, no audit log, no admin-only field. */
export interface CandidateFileSelf {
  profile: CandidateRecord;
  cv: CvDocument | null;
  timeline: TimelineEntrySelf[];
  deletion_request: DeletionRequestSelf | null;
}

export interface AuditEntry {
  admin_identifier: string;
  record_id: string;
  view_type: ViewType;
  cv_version_id: string | null;
  viewed_at: string;
}

export interface AuditLogPage {
  entries: AuditEntry[];
  next_cursor: string | null;
}

export interface NoteInput {
  tier: NoteTier;
  body: string;
}

export async function fetchAdminFile(
  recordId: string,
): Promise<CandidateFileAdmin> {
  const { data } = await api.get<CandidateFileAdmin>(
    `${ADMIN}/candidates/${recordId}/file`,
  );
  return data;
}

export async function fetchOwnFile(): Promise<CandidateFileSelf> {
  const { data } = await api.get<CandidateFileSelf>(`${ME}/file`);
  return data;
}

export async function createNote(
  recordId: string,
  note: NoteInput,
): Promise<AdminNote> {
  const { data } = await api.post<AdminNote>(
    `${ADMIN}/candidates/${recordId}/notes`,
    note,
  );
  return data;
}

export async function editNote(
  recordId: string,
  noteId: string,
  body: string,
): Promise<AdminNote> {
  const { data } = await api.put<AdminNote>(
    `${ADMIN}/candidates/${recordId}/notes/${noteId}`,
    { body },
  );
  return data;
}

export async function deleteNote(
  recordId: string,
  noteId: string,
): Promise<void> {
  await api.delete(`${ADMIN}/candidates/${recordId}/notes/${noteId}`);
}

export async function fetchAuditLog(
  recordId: string,
  cursor: string | null,
): Promise<AuditLogPage> {
  const { data } = await api.get<AuditLogPage>(
    `${ADMIN}/candidates/${recordId}/audit-log`,
    { params: cursor ? { cursor } : {} },
  );
  return data;
}

/** A fresh time-limited link to an Original_File; the view is audited server-side. */
export async function fetchAdminCvFileUrl(
  recordId: string,
  versionId: string,
): Promise<string> {
  const { data } = await api.get<{ url: string }>(
    `${ADMIN}/candidates/${recordId}/cv/versions/${versionId}/file`,
  );
  return /^https?:\/\//.test(data.url)
    ? data.url
    : `${API_ORIGIN}${CANDIDATES}${data.url}`;
}

export async function requestDeletion(): Promise<DeletionRequestSelf> {
  const { data } = await api.post<DeletionRequestSelf>(
    `${ME}/deletion-request`,
  );
  return data;
}

export async function cancelDeletion(): Promise<DeletionRequestSelf> {
  const { data } = await api.post<DeletionRequestSelf>(
    `${ME}/deletion-request/cancel`,
  );
  return data;
}

export async function fetchDeletionRequests(
  status: DeletionStatus | null,
): Promise<DeletionRequestAdmin[]> {
  const { data } = await api.get<DeletionRequestAdmin[]>(
    `${ADMIN}/deletion-requests`,
    { params: status ? { status } : {} },
  );
  return data;
}

export async function fulfilDeletion(
  requestId: string,
): Promise<DeletionRequestAdmin> {
  const { data } = await api.post<DeletionRequestAdmin>(
    `${ADMIN}/deletion-requests/${requestId}/fulfil`,
  );
  return data;
}

export async function retryDeletion(
  requestId: string,
): Promise<DeletionRequestAdmin> {
  const { data } = await api.post<DeletionRequestAdmin>(
    `${ADMIN}/deletion-requests/${requestId}/retry`,
  );
  return data;
}

interface FileErrorEnvelope {
  error?: { code?: string; field?: string; deletion_status?: DeletionStatus };
}

function errorOf(error: unknown): FileErrorEnvelope["error"] {
  if (!isAxiosError(error)) return undefined;
  const body = error.response?.data as FileErrorEnvelope | undefined;
  return typeof body === "object" && body !== null ? body.error : undefined;
}

/** An i18n key and its values for a rejected request. */
export interface ErrorMessage {
  key: string;
  values?: Record<string, string>;
}

/**
 * Map a backend error code to `<scope>.errors.<code>` when the scope knows it,
 * else `<scope>.errors.generic`. Conflicts naming a deletion status pass it on
 * as the untranslated value; callers translate it with `deletion.status.*`.
 */
export function errorMessage(
  scope: "file" | "notes" | "deletion",
  known: ReadonlySet<string>,
  error: unknown,
): ErrorMessage {
  const body = errorOf(error);
  const key =
    body?.code && known.has(body.code)
      ? `${scope}.errors.${body.code}`
      : `${scope}.errors.generic`;
  return body?.deletion_status
    ? { key, values: { status: body.deletion_status } }
    : { key };
}

export const FILE_ERRORS: ReadonlySet<string> = new Set([
  "not_found",
  "audit_unavailable",
  "dependency_unavailable",
]);
export const NOTE_ERRORS: ReadonlySet<string> = new Set([
  "validation_error",
  "forbidden",
  "not_found",
  "dependency_unavailable",
]);
export const DELETION_ERRORS: ReadonlySet<string> = new Set([
  "deletion_already_open",
  "deletion_not_cancellable",
  "deletion_not_fulfillable",
  "deletion_not_retryable",
  "erasure_storage_failed",
  "not_found",
  "dependency_unavailable",
]);
