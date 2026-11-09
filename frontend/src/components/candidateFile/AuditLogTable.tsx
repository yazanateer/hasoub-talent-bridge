import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { useAuditLog } from "@/lib/candidateFile/useAuditLog";
import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";

interface AuditLogTableProps {
  recordId: string;
  /** Fetch only while the audit tab is open, so opening the file never reads the log. */
  enabled: boolean;
}

/** The File_View_Audit_Log, newest first, one cursor page at a time. */
export function AuditLogTable({ recordId, enabled }: AuditLogTableProps) {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  const log = useAuditLog(recordId, enabled);

  if (log.isPending) {
    return <p role="status">{t("audit.loading")}</p>;
  }
  if (log.isError) {
    return (
      <p role="alert" className="text-destructive">
        {t("audit.errors.generic")}
      </p>
    );
  }
  const entries = log.data.pages.flatMap((page) => page.entries);

  return (
    <section className="flex flex-col gap-3">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold">{t("audit.title")}</h2>
        <p className="text-muted-foreground text-sm">{t("audit.intro")}</p>
      </div>
      {entries.length === 0 ? (
        <p>{t("audit.empty")}</p>
      ) : (
        <table className="w-full text-start text-sm">
          <thead>
            <tr className="border-b">
              <th className="py-1 pe-4 text-start">
                {t("audit.columns.time")}
              </th>
              <th className="py-1 pe-4 text-start">
                {t("audit.columns.admin")}
              </th>
              <th className="py-1 text-start">{t("audit.columns.view")}</th>
            </tr>
          </thead>
          <tbody>
            {entries.map((entry, index) => (
              <tr
                key={`${entry.viewed_at}-${index}`}
                data-testid="audit-entry"
                className="border-b"
              >
                <td className="py-1 pe-4">{formatDateTime(entry.viewed_at)}</td>
                <td className="py-1 pe-4">
                  <bdi>{entry.admin_identifier}</bdi>
                </td>
                <td className="py-1">
                  {t(`audit.viewTypes.${entry.view_type}`)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {log.hasNextPage && (
        <Button
          type="button"
          variant="outline"
          className="self-start"
          disabled={log.isFetchingNextPage}
          onClick={() => void log.fetchNextPage()}
        >
          {log.isFetchingNextPage ? t("audit.loading") : t("audit.loadMore")}
        </Button>
      )}
    </section>
  );
}
