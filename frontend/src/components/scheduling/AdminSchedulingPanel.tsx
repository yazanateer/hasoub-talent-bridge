import { useTranslation } from "react-i18next";

import { CounterProposalReview } from "@/components/scheduling/CounterProposalReview";
import { OutcomeForm } from "@/components/scheduling/OutcomeForm";
import { ReasonForm } from "@/components/scheduling/ReasonForm";
import { SlotProposalForm } from "@/components/scheduling/SlotProposalForm";
import { SlotTime } from "@/components/scheduling/SlotTime";
import { Button } from "@/components/ui/button";
import type { LifecycleState } from "@/lib/candidates/candidatesApi";
import { schedulingErrorKey } from "@/lib/scheduling/errors";
import type {
  MeetingAdmin,
  SchedulingRequestAdmin,
} from "@/lib/scheduling/schedulingApi";
import { useNow } from "@/lib/scheduling/useNow";
import {
  useAcceptCounter,
  useCancelMeetingAsAdmin,
  useProposeSlots,
  useRecordOutcome,
  useRejectCounter,
  useSchedulingHistory,
  useWithdrawRequest,
} from "@/lib/scheduling/useScheduling";

interface AdminSchedulingPanelProps {
  recordId: string;
  lifecycleState: LifecycleState;
}

const OPEN = new Set(["Proposed", "Countered"]);

function MeetingDetails({ meeting }: { meeting: MeetingAdmin }) {
  const { t } = useTranslation();
  return (
    <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
      <dt className="font-medium">{t("scheduling.meeting.status")}</dt>
      <dd>{t(`scheduling.meetingStatus.${meeting.status}`)}</dd>
      <dt className="font-medium">{t("scheduling.meeting.when")}</dt>
      <dd>
        <SlotTime
          start={meeting.start}
          durationMinutes={meeting.duration_minutes}
        />
      </dd>
      <dt className="font-medium">{t("scheduling.meeting.format")}</dt>
      <dd>
        {t(`scheduling.format.kinds.${meeting.format.kind}`)}:{" "}
        <span className="break-all">{meeting.format.detail}</span>
      </dd>
      {meeting.cancel_reason && (
        <>
          <dt className="font-medium">
            {t("scheduling.meeting.cancelReason")}
          </dt>
          <dd className="whitespace-pre-line">{meeting.cancel_reason}</dd>
        </>
      )}
      {meeting.outcome && (
        <>
          <dt className="font-medium">
            {t("scheduling.admin.outcomeRecorded")}
          </dt>
          <dd className="flex flex-col gap-1">
            <span>{t(`scheduling.outcome.${meeting.outcome.decision}`)}</span>
            <span className="whitespace-pre-line">
              {meeting.outcome.write_up}
            </span>
          </dd>
        </>
      )}
    </dl>
  );
}

function HistoryItem({ request }: { request: SchedulingRequestAdmin }) {
  const { t, i18n } = useTranslation();
  const created = new Intl.DateTimeFormat(i18n.language, {
    dateStyle: "medium",
  }).format(new Date(request.created_at));
  return (
    <li className="flex flex-col gap-2 rounded-lg border p-3">
      <p className="text-sm">
        <span className="font-medium">
          {t(`scheduling.requestStatus.${request.status}`)}
        </span>{" "}
        · {t("scheduling.admin.requestCreated", { when: created })}
        {request.replaces_meeting_id && (
          <> · {t("scheduling.admin.replacesMeeting")}</>
        )}
      </p>
      <ul className="text-muted-foreground flex flex-col gap-1 text-sm">
        {request.slots.map((slot) => (
          <li key={slot.id}>
            <SlotTime
              start={slot.start}
              durationMinutes={slot.duration_minutes}
            />
          </li>
        ))}
      </ul>
      {request.meeting && <MeetingDetails meeting={request.meeting} />}
    </li>
  );
}

/**
 * HL_Admin scheduling for one candidate record: propose, review a counter,
 * reschedule, cancel, record the outcome, and the request history (14.1).
 */
export function AdminSchedulingPanel({
  recordId,
  lifecycleState,
}: AdminSchedulingPanelProps) {
  const { t } = useTranslation();
  const history = useSchedulingHistory(recordId);
  const propose = useProposeSlots(recordId);
  const withdraw = useWithdrawRequest(recordId);
  const acceptCounter = useAcceptCounter(recordId);
  const rejectCounter = useRejectCounter(recordId);
  const cancel = useCancelMeetingAsAdmin(recordId);
  const outcome = useRecordOutcome(recordId);
  const now = useNow();

  if (history.isPending) {
    return <p role="status">{t("common.loading")}</p>;
  }
  if (history.isError) {
    return (
      <p role="alert" className="text-destructive">
        {t(schedulingErrorKey(history.error))}
      </p>
    );
  }

  const requests = history.data;
  const open = requests.find((request) => OPEN.has(request.status));
  const live = requests
    .map((request) => request.meeting)
    .find((meeting) => meeting?.status === "Confirmed");
  const started = live ? new Date(live.start).getTime() <= now : false;
  const canPropose =
    !open &&
    ((lifecycleState === "Under_Review" && !live) ||
      (lifecycleState === "One_on_One_Scheduled" && live && !started));
  const counterSlots =
    open?.status === "Countered"
      ? open.slots.filter((slot) => slot.origin === "counter")
      : [];
  const notDelivered = propose.data?.notification_delivered === false;

  return (
    <section className="flex flex-col gap-4">
      <h2 className="text-xl font-semibold">{t("scheduling.admin.title")}</h2>
      {notDelivered && (
        <p role="status" className="text-destructive text-sm">
          {t("scheduling.admin.notificationNotDelivered")}
        </p>
      )}
      {live && (
        <section className="flex flex-col gap-3 rounded-lg border p-4">
          <h3 className="font-semibold">{t("scheduling.meeting.title")}</h3>
          <MeetingDetails meeting={live} />
          {live.reschedule_requests.length > 0 && (
            <div className="flex flex-col gap-1 text-sm">
              <p className="font-medium">
                {t("scheduling.admin.rescheduleRequests")}
              </p>
              <ul className="flex flex-col gap-1">
                {live.reschedule_requests.map((request) => (
                  <li key={request.id} className="whitespace-pre-line">
                    <SlotTime start={request.requested_at} />:{" "}
                    {request.reason ?? t("scheduling.admin.noReason")}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </section>
      )}
      {open && (
        <section className="flex flex-col gap-3 rounded-lg border p-4">
          <h3 className="font-semibold">
            {t("scheduling.admin.proposedSlots")}
          </h3>
          <p className="text-sm">
            {t(`scheduling.requestStatus.${open.status}`)}
          </p>
          <ul className="flex flex-col gap-1 text-sm">
            {open.slots
              .filter((slot) => slot.origin === "proposal")
              .map((slot) => (
                <li key={slot.id}>
                  <SlotTime
                    start={slot.start}
                    durationMinutes={slot.duration_minutes}
                  />
                </li>
              ))}
          </ul>
          {withdraw.error ? (
            <p role="alert" className="text-destructive text-sm">
              {t(schedulingErrorKey(withdraw.error))}
            </p>
          ) : null}
          <div>
            <Button
              variant="outline"
              disabled={withdraw.isPending}
              onClick={() =>
                void withdraw.mutateAsync(open.id).catch(() => undefined)
              }
            >
              {t("scheduling.admin.withdraw")}
            </Button>
          </div>
        </section>
      )}
      {open && counterSlots.length > 0 && (
        <CounterProposalReview
          counterSlots={counterSlots}
          busy={acceptCounter.isPending || rejectCounter.isPending}
          error={acceptCounter.error ?? rejectCounter.error}
          onAccept={(slotId) =>
            void acceptCounter
              .mutateAsync({ requestId: open.id, slotId })
              .catch(() => undefined)
          }
          onReject={() =>
            void rejectCounter.mutateAsync(open.id).catch(() => undefined)
          }
        />
      )}
      {canPropose && (
        <SlotProposalForm
          mode="proposal"
          titleKey={
            live
              ? "scheduling.admin.proposeReschedule"
              : "scheduling.admin.propose"
          }
          hintKey="scheduling.admin.proposeHint"
          submitKey="scheduling.admin.submitProposal"
          busy={propose.isPending}
          error={propose.error}
          onSubmit={(body) => propose.mutateAsync(body)}
        />
      )}
      {live && !started && (
        <ReasonForm
          id="admin-cancel-reason"
          titleKey="scheduling.meeting.cancel"
          submitKey="scheduling.meeting.cancel"
          destructive
          busy={cancel.isPending}
          error={cancel.error}
          onSubmit={(reason) =>
            cancel.mutateAsync({ meetingId: live.id, reason })
          }
        />
      )}
      {live && started && !live.outcome && (
        <OutcomeForm
          busy={outcome.isPending}
          error={outcome.error}
          onSubmit={(body) => outcome.mutateAsync({ meetingId: live.id, body })}
        />
      )}
      <section className="flex flex-col gap-2">
        <h3 className="font-semibold">{t("scheduling.admin.history")}</h3>
        {requests.length === 0 ? (
          <p className="text-muted-foreground text-sm">
            {t("scheduling.admin.historyEmpty")}
          </p>
        ) : (
          <ul className="flex flex-col gap-2">
            {requests.map((request) => (
              <HistoryItem key={request.id} request={request} />
            ))}
          </ul>
        )}
      </section>
    </section>
  );
}

export default AdminSchedulingPanel;
