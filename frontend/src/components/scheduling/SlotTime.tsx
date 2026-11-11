import { useTranslation } from "react-i18next";

import { formatInstant } from "@/lib/scheduling/time";

interface SlotTimeProps {
  /** A UTC instant from the API. */
  start: string;
  durationMinutes?: number;
}

/** A Slot or Meeting time in the viewer's time zone, with the zone name (14.5). */
export function SlotTime({ start, durationMinutes }: SlotTimeProps) {
  const { t, i18n } = useTranslation();
  const when = formatInstant(start, i18n.language);
  return (
    <time dateTime={start}>
      {durationMinutes === undefined
        ? when
        : t("scheduling.slot.summary", { when, minutes: durationMinutes })}
    </time>
  );
}

export default SlotTime;
