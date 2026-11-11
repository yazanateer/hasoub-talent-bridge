import { Trans, useTranslation } from "react-i18next";

import type { TimelineEntrySelf } from "@/lib/candidateFile/candidateFileApi";
import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";

type FileTimelineEntry = TimelineEntrySelf & { actor_id?: string };

/** The Candidate_Timeline, oldest first. The actor is shown only on admin entries. */
export function FileTimeline({ entries }: { entries: FileTimelineEntry[] }) {
  const { t, i18n } = useTranslation();
  const formatDateTime = useFormatDateTime();
  const eventLabel = (type: string) => {
    const key = `file.timeline.events.${type}`;
    return t(i18n.exists(key) ? key : "file.timeline.events.other");
  };

  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">{t("file.sections.timeline")}</h2>
      {entries.length === 0 ? (
        <p>{t("file.timeline.empty")}</p>
      ) : (
        <ol className="border-s ps-4">
          {entries.map((entry, index) => (
            <li
              key={`${entry.created_at}-${index}`}
              data-testid="file-timeline-entry"
              className="flex flex-col py-1"
            >
              <span className="font-medium">
                {eventLabel(entry.event_type)}
              </span>
              <span className="text-muted-foreground text-sm">
                {formatDateTime(entry.created_at)}
                {entry.actor_id && (
                  <>
                    {" "}
                    <Trans
                      i18nKey="file.timeline.by"
                      values={{ actor: entry.actor_id }}
                      components={{ bdi: <bdi /> }}
                    />
                  </>
                )}
              </span>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}
