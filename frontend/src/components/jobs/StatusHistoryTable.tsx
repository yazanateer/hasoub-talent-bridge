import { useTranslation } from "react-i18next";

import { formatDateTime } from "@/components/jobs/format";
import type { StatusHistoryEntry } from "@/lib/jobs/jobsApi";

export function StatusHistoryTable({
  entries,
}: {
  entries: readonly StatusHistoryEntry[];
}) {
  const { t, i18n } = useTranslation();
  return (
    <table className="w-full text-start text-sm">
      <caption className="mb-2 text-start font-semibold">
        {t("jobs.admin.history")}
      </caption>
      <thead>
        <tr className="border-b">
          <th className="py-1 pe-3 text-start font-medium">
            {t("jobs.history.reason")}
          </th>
          <th className="py-1 pe-3 text-start font-medium">
            {t("jobs.fields.status")}
          </th>
          <th className="py-1 pe-3 text-start font-medium">
            {t("jobs.history.actor")}
          </th>
          <th className="py-1 text-start font-medium">
            {t("jobs.fields.createdAt")}
          </th>
        </tr>
      </thead>
      <tbody>
        {entries.map((entry) => (
          <tr key={entry.id} className="border-b last:border-b-0">
            <td className="py-1 pe-3">{t(`jobs.reason.${entry.reason}`)}</td>
            <td className="py-1 pe-3">{t(`jobs.status.${entry.to_status}`)}</td>
            <td className="py-1 pe-3">
              {entry.actor_is_system ? (
                t("jobs.system")
              ) : (
                <span dir="ltr" className="font-mono text-xs">
                  {entry.actor_id}
                </span>
              )}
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
