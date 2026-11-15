import { useTranslation } from "react-i18next";

import { formatDateTime } from "@/components/jobs/format";
import type { TimelineAdminEntry } from "@/lib/applications/schemas";

/** The HL_Admin view of an application's timeline, oldest first. */
export function ApplicationTimelineList({
  entries,
}: {
  entries: readonly TimelineAdminEntry[];
}) {
  const { t, i18n } = useTranslation();
  return (
    <table className="w-full text-start text-sm">
      <caption className="mb-2 text-start font-semibold">
        {t("applications.timeline.title")}
      </caption>
      <thead>
        <tr className="border-b">
          <th className="py-1 pe-3 text-start font-medium">
            {t("applications.timeline.from")}
          </th>
          <th className="py-1 pe-3 text-start font-medium">
            {t("applications.timeline.to")}
          </th>
          <th className="py-1 pe-3 text-start font-medium">
            {t("applications.timeline.actor")}
          </th>
          <th className="py-1 text-start font-medium">
            {t("applications.timeline.when")}
          </th>
        </tr>
      </thead>
      <tbody>
        {entries.map((entry, index) => (
          <tr
            key={`${entry.created_at}-${index}`}
            className="border-b last:border-b-0"
            data-testid="timeline-entry"
          >
            <td className="py-1 pe-3">
              {entry.from_status
                ? t(`applications.status.${entry.from_status}`)
                : t("applications.timeline.created")}
            </td>
            <td className="py-1 pe-3">
              {t(`applications.status.${entry.to_status}`)}
            </td>
            <td className="py-1 pe-3">
              <span className="flex flex-wrap items-center gap-2">
                {t(`applications.timeline.actorKind.${entry.actor_kind}`)}
                {entry.actor_kind !== "System" && (
                  <span dir="ltr" className="font-mono text-xs">
                    {entry.actor_id}
                  </span>
                )}
                {entry.is_override && (
                  <span
                    data-testid="override-marker"
                    className="rounded-md border px-1.5 py-0.5 text-xs font-medium"
                  >
                    {t("applications.timeline.override")}
                  </span>
                )}
              </span>
            </td>
            <td className="py-1">
              {formatDateTime(entry.created_at, i18n.language)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
