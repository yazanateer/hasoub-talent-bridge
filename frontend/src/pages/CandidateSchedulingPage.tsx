import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { ReasonForm } from "@/components/scheduling/ReasonForm";
import { SlotProposalForm } from "@/components/scheduling/SlotProposalForm";
import { SlotTime } from "@/components/scheduling/SlotTime";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { StatusBadge } from "@/components/patterns/StatusBadge";
import { Button } from "@/components/ui/button";
import { CANDIDATE_PROFILE_PATH } from "@/lib/candidates/paths";
import { schedulingErrorKey } from "@/lib/scheduling/errors";
// Candidate-facing shapes only: they define no write-up or outcome field (14.6).
import type {
  MeetingSelf,
  SchedulingRequestSelf,
} from "@/lib/scheduling/schedulingApi";
import { useNow } from "@/lib/scheduling/useNow";
import {
  useCancelMeetingAsCandidate,
  useOwnSchedulingRequest,
  useRequestReschedule,
  useSelectSlot,
  useSubmitCounter,
} from "@/lib/scheduling/useScheduling";
import { SchedulingThreadPrompt } from "@/components/threads/SchedulingThreadPrompt";

function MeetingCard({ meeting }: { meeting: MeetingSelf }) {
  const { t } = useTranslation();
  return (
    <section className="bg-card flex flex-col gap-2 rounded-lg border p-4">
      <h2 className="font-semibold">{t("scheduling.meeting.title")}</h2>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        <dt className="font-medium">{t("scheduling.meeting.status")}</dt>
        <dd>
          <StatusBadge kind="meeting" value={meeting.status} />
        </dd>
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
      </dl>
    </section>
  );
}

/** The confirmed Meeting the candidate can act on: this request's, or the one it would move. */
function confirmedMeeting(request: SchedulingRequestSelf): MeetingSelf | null {
  for (const meeting of [request.meeting, request.replaces_meeting]) {
    if (meeting?.status === "Confirmed") return meeting;
  }
  return null;
}

const STATUS_MESSAGE: Partial<Record<SchedulingRequestSelf["status"], string>> =
  {
    Countered: "scheduling.candidate.countered",
    Unresolved: "scheduling.candidate.unresolved",
    Withdrawn: "scheduling.candidate.withdrawn",
    Cancelled: "scheduling.candidate.cancelled",
  };

/**
 * The Candidate's one-on-one: view proposed slots, select one, submit one
 * counter-proposal, ask to reschedule and cancel (14.2).
 */
export function CandidateSchedulingPage() {
  const { t } = useTranslation();
  const current = useOwnSchedulingRequest();
  const select = useSelectSlot();
  const counter = useSubmitCounter();
  const reschedule = useRequestReschedule();
  const cancel = useCancelMeetingAsCandidate();
  const now = useNow();

  const back = (
    <Link
      to={CANDIDATE_PROFILE_PATH}
      className="text-brand font-medium underline-offset-4 hover:underline"
    >
      {t("candidate.profile.title")}
    </Link>
  );

  if (current.isPending) {
    return (
      <Page width="form">
        <LoadingState />
      </Page>
    );
  }
  if (current.isError) {
    return (
      <Page width="form">
        <ErrorState
          message={t(schedulingErrorKey(current.error))}
          onRetry={() => void current.refetch()}
        />
      </Page>
    );
  }

  const request = current.data;
  const meeting = request ? confirmedMeeting(request) : null;
  const upcoming = meeting ? new Date(meeting.start).getTime() > now : false;
  const proposing = request?.status === "Proposed";

  return (
    <Page width="form">
      <PageHeader title={t("scheduling.candidate.title")} meta={back} />
      {!request && <p>{t("scheduling.candidate.none")}</p>}
      {request && STATUS_MESSAGE[request.status] && (
        <p role="status">{t(STATUS_MESSAGE[request.status] ?? "")}</p>
      )}
      {request?.status === "Unresolved" && <SchedulingThreadPrompt />}
      {request?.status === "Confirmed" && meeting && (
        <p role="status">{t("scheduling.candidate.confirmed")}</p>
      )}
      {request?.meeting && request.meeting.status !== "Confirmed" && (
        <MeetingCard meeting={request.meeting} />
      )}
      {meeting && <MeetingCard meeting={meeting} />}
      {request && proposing && (
        <section className="bg-card flex flex-col gap-3 rounded-lg border p-4">
          <p>
            {t(
              request.replaces_meeting
                ? "scheduling.candidate.newTimes"
                : "scheduling.candidate.choose",
            )}
          </p>
          <p className="text-sm">
            {t(`scheduling.format.kinds.${request.format.kind}`)}:{" "}
            <span className="break-all">{request.format.detail}</span>
          </p>
          <ul className="flex flex-col gap-2">
            {request.slots.map((slot) => (
              <li key={slot.id} className="flex flex-wrap items-center gap-3">
                <SlotTime
                  start={slot.start}
                  durationMinutes={slot.duration_minutes}
                />
                <Button
                  size="sm"
                  disabled={select.isPending}
                  onClick={() =>
                    void select
                      .mutateAsync({ requestId: request.id, slotId: slot.id })
                      .catch(() => undefined)
                  }
                >
                  {t("scheduling.candidate.select")}
                </Button>
              </li>
            ))}
          </ul>
          {select.error ? (
            <p role="alert" className="text-destructive text-sm">
              {t(schedulingErrorKey(select.error))}
            </p>
          ) : null}
        </section>
      )}
      {request && proposing && (
        <SlotProposalForm
          mode="counter"
          titleKey="scheduling.candidate.counterTitle"
          hintKey="scheduling.candidate.counterHint"
          submitKey="scheduling.candidate.submitCounter"
          busy={counter.isPending}
          error={counter.error}
          onSubmit={(slots) =>
            counter.mutateAsync({ requestId: request.id, slots })
          }
        />
      )}
      {request?.status === "Countered" && request.counter_slots.length > 0 && (
        <ul className="text-muted-foreground flex flex-col gap-1 text-sm">
          {request.counter_slots.map((slot) => (
            <li key={slot.id}>
              <SlotTime
                start={slot.start}
                durationMinutes={slot.duration_minutes}
              />
            </li>
          ))}
        </ul>
      )}
      {meeting && upcoming && (
        <>
          {reschedule.isSuccess && (
            <p role="status">{t("scheduling.candidate.rescheduleSent")}</p>
          )}
          <ReasonForm
            id="candidate-reschedule-reason"
            titleKey="scheduling.candidate.rescheduleTitle"
            submitKey="scheduling.candidate.requestReschedule"
            busy={reschedule.isPending}
            error={reschedule.error}
            onSubmit={(reason) =>
              reschedule.mutateAsync({ meetingId: meeting.id, reason })
            }
          />
          <ReasonForm
            id="candidate-cancel-reason"
            titleKey="scheduling.meeting.cancel"
            submitKey="scheduling.meeting.cancel"
            destructive
            busy={cancel.isPending}
            error={cancel.error}
            onSubmit={(reason) =>
              cancel.mutateAsync({ meetingId: meeting.id, reason })
            }
          />
        </>
      )}
    </Page>
  );
}

export default CandidateSchedulingPage;
