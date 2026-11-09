import { isAxiosError } from "axios";

import { api } from "@/lib/api";

/** candidate-service behind the single public API origin. */
const CANDIDATES = "/candidates";
const ADMIN = `${CANDIDATES}/admin`;
const OWN = `${CANDIDATES}/candidates/me`;
const MEETINGS = `${CANDIDATES}/meetings`;

export const REQUEST_STATUSES = [
  "Proposed",
  "Countered",
  "Confirmed",
  "Withdrawn",
  "Cancelled",
  "Unresolved",
] as const;
export type SchedulingRequestStatus = (typeof REQUEST_STATUSES)[number];

export const MEETING_STATUSES = [
  "Confirmed",
  "Cancelled",
  "Completed",
] as const;
export type MeetingStatus = (typeof MEETING_STATUSES)[number];

export const FORMAT_KINDS = ["video", "phone", "in_person"] as const;
export type FormatKind = (typeof FORMAT_KINDS)[number];

export type OutcomeDecision = "approve" | "decline";

/** A slot to submit; `start` is an ISO 8601 instant in UTC. */
export interface SlotInput {
  start: string;
  duration_minutes: number;
}

export interface MeetingFormat {
  kind: FormatKind;
  detail: string;
}

// Candidate-facing shapes (*Self). They define no outcome or write-up field.

export interface SlotSelf {
  id: string;
  start: string;
  duration_minutes: number;
}

export interface MeetingSelf {
  id: string;
  status: MeetingStatus;
  start: string;
  duration_minutes: number;
  format: MeetingFormat;
  cancel_reason: string | null;
}

export interface SchedulingRequestSelf {
  id: string;
  status: SchedulingRequestStatus;
  slots: SlotSelf[];
  counter_slots: SlotSelf[];
  format: MeetingFormat;
  meeting: MeetingSelf | null;
  replaces_meeting: MeetingSelf | null;
}

// HL_Admin-facing shapes (*Admin).

export interface SlotAdmin {
  id: string;
  origin: "proposal" | "counter";
  start: string;
  duration_minutes: number;
}

export interface RescheduleRequestAdmin {
  id: string;
  requested_by_account_id: string;
  reason: string | null;
  requested_at: string;
}

export interface MeetingOutcomeAdmin {
  decision: OutcomeDecision;
  write_up: string;
  recorded_by_account_id: string;
  recorded_at: string;
}

export interface MeetingAdmin {
  id: string;
  record_id: string;
  status: MeetingStatus;
  start: string;
  duration_minutes: number;
  format: MeetingFormat;
  owner_admin_account_id: string;
  cancel_reason: string | null;
  cancelled_by_role: "HL_Admin" | "Candidate" | null;
  reschedule_requests: RescheduleRequestAdmin[];
  outcome: MeetingOutcomeAdmin | null;
}

export interface SchedulingRequestAdmin {
  id: string;
  record_id: string;
  status: SchedulingRequestStatus;
  proposed_by: string;
  slots: SlotAdmin[];
  format: MeetingFormat;
  meeting: MeetingAdmin | null;
  replaces_meeting_id: string | null;
  created_at: string;
  /** Set on the propose response only: whether the candidate's email went out. */
  notification_delivered: boolean | null;
}

export interface SlotProposalInput {
  slots: SlotInput[];
  format: MeetingFormat;
}

export interface OutcomeInput {
  decision: OutcomeDecision;
  write_up: string;
  decline_message: string | null;
}

// HL_Admin calls.

export async function proposeSlots(
  recordId: string,
  body: SlotProposalInput,
): Promise<SchedulingRequestAdmin> {
  const { data } = await api.post<SchedulingRequestAdmin>(
    `${ADMIN}/candidates/${recordId}/scheduling-requests`,
    body,
  );
  return data;
}

export async function fetchSchedulingHistory(
  recordId: string,
): Promise<SchedulingRequestAdmin[]> {
  const { data } = await api.get<SchedulingRequestAdmin[]>(
    `${ADMIN}/candidates/${recordId}/scheduling-requests`,
  );
  return data;
}

export async function withdrawRequest(
  requestId: string,
): Promise<SchedulingRequestAdmin> {
  const { data } = await api.post<SchedulingRequestAdmin>(
    `${ADMIN}/scheduling-requests/${requestId}/withdraw`,
  );
  return data;
}

export async function acceptCounter(
  requestId: string,
  slotId: string,
): Promise<MeetingAdmin> {
  const { data } = await api.post<MeetingAdmin>(
    `${ADMIN}/scheduling-requests/${requestId}/counter-proposal/accept`,
    { slot_id: slotId },
  );
  return data;
}

export async function rejectCounter(
  requestId: string,
): Promise<SchedulingRequestAdmin> {
  const { data } = await api.post<SchedulingRequestAdmin>(
    `${ADMIN}/scheduling-requests/${requestId}/counter-proposal/reject`,
  );
  return data;
}

export async function recordOutcome(
  meetingId: string,
  body: OutcomeInput,
): Promise<MeetingAdmin> {
  const { data } = await api.post<MeetingAdmin>(
    `${ADMIN}/meetings/${meetingId}/outcome`,
    body,
  );
  return data;
}

export async function fetchPendingOutcome(): Promise<MeetingAdmin[]> {
  const { data } = await api.get<MeetingAdmin[]>(
    `${ADMIN}/meetings/pending-outcome`,
  );
  return data;
}

export async function fetchMeetingsOnDay(
  day: string,
  utcOffsetMinutes: number,
): Promise<MeetingAdmin[]> {
  const { data } = await api.get<MeetingAdmin[]>(`${ADMIN}/meetings`, {
    params: { day, utc_offset_minutes: utcOffsetMinutes },
  });
  return data;
}

export async function cancelMeetingAsAdmin(
  meetingId: string,
  reason: string | null,
): Promise<MeetingAdmin> {
  const { data } = await api.post<MeetingAdmin>(
    `${MEETINGS}/${meetingId}/cancel`,
    { reason },
  );
  return data;
}

// Candidate calls.

/** The caller's current scheduling request, or null when none exists. */
export async function fetchOwnSchedulingRequest(): Promise<SchedulingRequestSelf | null> {
  try {
    const { data } = await api.get<SchedulingRequestSelf>(
      `${OWN}/scheduling-request`,
    );
    return data;
  } catch (error) {
    if (isAxiosError(error) && error.response?.status === 404) return null;
    throw error;
  }
}

export async function selectSlot(
  requestId: string,
  slotId: string,
): Promise<MeetingSelf> {
  const { data } = await api.post<MeetingSelf>(
    `${OWN}/scheduling-requests/${requestId}/select`,
    { slot_id: slotId },
  );
  return data;
}

export async function submitCounter(
  requestId: string,
  slots: SlotInput[],
): Promise<SchedulingRequestSelf> {
  const { data } = await api.post<SchedulingRequestSelf>(
    `${OWN}/scheduling-requests/${requestId}/counter-proposal`,
    { slots },
  );
  return data;
}

export async function requestReschedule(
  meetingId: string,
  reason: string | null,
): Promise<MeetingSelf> {
  const { data } = await api.post<MeetingSelf>(
    `${OWN}/meetings/${meetingId}/reschedule-request`,
    { reason },
  );
  return data;
}

export async function cancelMeetingAsCandidate(
  meetingId: string,
  reason: string | null,
): Promise<MeetingSelf> {
  const { data } = await api.post<MeetingSelf>(
    `${MEETINGS}/${meetingId}/cancel`,
    { reason },
  );
  return data;
}
