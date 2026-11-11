import { useTranslation } from "react-i18next";

import { SlotTime } from "@/components/scheduling/SlotTime";
import { Button } from "@/components/ui/button";
import { schedulingErrorKey } from "@/lib/scheduling/errors";
import type { SlotAdmin } from "@/lib/scheduling/schedulingApi";

interface CounterProposalReviewProps {
  counterSlots: SlotAdmin[];
  onAccept: (slotId: string) => void;
  onReject: () => void;
  error: unknown;
  busy: boolean;
}

/** HL_Admin review of a Candidate's Counter_Proposal: accept one slot or reject all. */
export function CounterProposalReview({
  counterSlots,
  onAccept,
  onReject,
  error,
  busy,
}: CounterProposalReviewProps) {
  const { t } = useTranslation();
  return (
    <section className="flex flex-col gap-3 rounded-lg border p-4">
      <h3 className="font-semibold">{t("scheduling.admin.counterTitle")}</h3>
      <ul className="flex flex-col gap-2">
        {counterSlots.map((slot) => (
          <li key={slot.id} className="flex flex-wrap items-center gap-3">
            <SlotTime
              start={slot.start}
              durationMinutes={slot.duration_minutes}
            />
            <Button size="sm" disabled={busy} onClick={() => onAccept(slot.id)}>
              {t("scheduling.admin.acceptCounter")}
            </Button>
          </li>
        ))}
      </ul>
      {error ? (
        <p role="alert" className="text-destructive text-sm">
          {t(schedulingErrorKey(error))}
        </p>
      ) : null}
      <div>
        <Button variant="destructive" disabled={busy} onClick={onReject}>
          {t("scheduling.admin.rejectCounter")}
        </Button>
      </div>
    </section>
  );
}

export default CounterProposalReview;
