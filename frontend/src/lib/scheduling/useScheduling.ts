import {
  useMutation,
  useQueries,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import { adminRecordQueryKey } from "@/lib/candidates/useAdminReview";
import { OWN_RECORD_QUERY_KEY } from "@/lib/candidates/useCandidate";
import {
  acceptCounter,
  cancelMeetingAsAdmin,
  cancelMeetingAsCandidate,
  fetchMeetingsOnDay,
  fetchOwnSchedulingRequest,
  fetchPendingOutcome,
  fetchSchedulingHistory,
  type OutcomeInput,
  proposeSlots,
  recordOutcome,
  rejectCounter,
  requestReschedule,
  selectSlot,
  type SlotInput,
  type SlotProposalInput,
  submitCounter,
  withdrawRequest,
} from "@/lib/scheduling/schedulingApi";

export const OWN_SCHEDULING_QUERY_KEY = ["scheduling", "me"] as const;
export const PENDING_OUTCOME_QUERY_KEY = [
  "scheduling",
  "pending-outcome",
] as const;

export function schedulingHistoryQueryKey(recordId: string) {
  return ["scheduling", "admin", recordId] as const;
}

// HL_Admin.

export function useSchedulingHistory(recordId: string) {
  return useQuery({
    queryKey: schedulingHistoryQueryKey(recordId),
    queryFn: () => fetchSchedulingHistory(recordId),
    retry: false,
  });
}

/** Every admin action may change the history and the record's lifecycle state. */
function useAdminSchedulingAction<TArgs, TResult>(
  recordId: string,
  action: (args: TArgs) => Promise<TResult>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSettled: () => {
      void queryClient.invalidateQueries({
        queryKey: schedulingHistoryQueryKey(recordId),
      });
      void queryClient.invalidateQueries({
        queryKey: adminRecordQueryKey(recordId),
      });
      void queryClient.invalidateQueries({
        queryKey: PENDING_OUTCOME_QUERY_KEY,
      });
    },
  });
}

export function useProposeSlots(recordId: string) {
  return useAdminSchedulingAction(recordId, (body: SlotProposalInput) =>
    proposeSlots(recordId, body),
  );
}

export function useWithdrawRequest(recordId: string) {
  return useAdminSchedulingAction(recordId, (requestId: string) =>
    withdrawRequest(requestId),
  );
}

export function useAcceptCounter(recordId: string) {
  return useAdminSchedulingAction(
    recordId,
    (args: { requestId: string; slotId: string }) =>
      acceptCounter(args.requestId, args.slotId),
  );
}

export function useRejectCounter(recordId: string) {
  return useAdminSchedulingAction(recordId, (requestId: string) =>
    rejectCounter(requestId),
  );
}

export function useRecordOutcome(recordId: string) {
  return useAdminSchedulingAction(
    recordId,
    (args: { meetingId: string; body: OutcomeInput }) =>
      recordOutcome(args.meetingId, args.body),
  );
}

export function useCancelMeetingAsAdmin(recordId: string) {
  return useAdminSchedulingAction(
    recordId,
    (args: { meetingId: string; reason: string | null }) =>
      cancelMeetingAsAdmin(args.meetingId, args.reason),
  );
}

export function usePendingOutcome() {
  return useQuery({
    queryKey: PENDING_OUTCOME_QUERY_KEY,
    queryFn: fetchPendingOutcome,
  });
}

export function meetingsOnDayQueryKey(day: string, utcOffsetMinutes: number) {
  return ["scheduling", "day", day, utcOffsetMinutes] as const;
}

export function useMeetingsOnDay(day: string, utcOffsetMinutes: number) {
  return useQuery({
    queryKey: meetingsOnDayQueryKey(day, utcOffsetMinutes),
    queryFn: () => fetchMeetingsOnDay(day, utcOffsetMinutes),
  });
}

/**
 * The meetings of several local days, one existing per-day request each
 * (design 3.9, gap G3). Each day uses its own UTC offset (daylight saving).
 */
export function useMeetingsOnDays(days: readonly string[]) {
  return useQueries({
    queries: days.map((day) => {
      const offset = -new Date(`${day}T12:00:00`).getTimezoneOffset();
      return {
        queryKey: meetingsOnDayQueryKey(day, offset),
        queryFn: () => fetchMeetingsOnDay(day, offset),
      };
    }),
  });
}

// Candidate.

export function useOwnSchedulingRequest() {
  return useQuery({
    queryKey: OWN_SCHEDULING_QUERY_KEY,
    queryFn: fetchOwnSchedulingRequest,
    retry: false,
  });
}

function useCandidateSchedulingAction<TArgs, TResult>(
  action: (args: TArgs) => Promise<TResult>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSettled: () => {
      void queryClient.invalidateQueries({
        queryKey: OWN_SCHEDULING_QUERY_KEY,
      });
      void queryClient.invalidateQueries({ queryKey: OWN_RECORD_QUERY_KEY });
    },
  });
}

export function useSelectSlot() {
  return useCandidateSchedulingAction(
    (args: { requestId: string; slotId: string }) =>
      selectSlot(args.requestId, args.slotId),
  );
}

export function useSubmitCounter() {
  return useCandidateSchedulingAction(
    (args: { requestId: string; slots: SlotInput[] }) =>
      submitCounter(args.requestId, args.slots),
  );
}

export function useRequestReschedule() {
  return useCandidateSchedulingAction(
    (args: { meetingId: string; reason: string | null }) =>
      requestReschedule(args.meetingId, args.reason),
  );
}

export function useCancelMeetingAsCandidate() {
  return useCandidateSchedulingAction(
    (args: { meetingId: string; reason: string | null }) =>
      cancelMeetingAsCandidate(args.meetingId, args.reason),
  );
}
