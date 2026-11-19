import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";
import { useThreadEvents } from "@/lib/threads/useReferrerThreads";

/** The HL-only Thread_Event log of a Referrer_Thread, oldest first (threads 13.5). */
export function ThreadEventsList({ threadId }: { threadId: string }) {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  const { query, events } = useThreadEvents(threadId);
  return (
    <section className="flex min-w-0 flex-col gap-2">
      <h2 className="text-lg font-semibold">
        {t("threads.admin.events.title")}
      </h2>
      {query.isPending && <p role="status">{t("threads.view.loading")}</p>}
      {query.isError && (
        <div role="alert" className="flex flex-col items-start gap-2">
          <p className="text-destructive">{t("threads.list.error")}</p>
          <Button
            type="button"
            variant="outline"
            onClick={() => void query.refetch()}
          >
            {t("threads.list.retry")}
          </Button>
        </div>
      )}
      {events !== undefined && events.length === 0 && (
        <p>{t("threads.admin.events.empty")}</p>
      )}
      {events !== undefined && events.length > 0 && (
        <ol className="flex flex-col gap-1 text-sm" data-testid="thread-events">
          {events.map((event) => (
            <li key={event.id} className="flex flex-wrap gap-x-2">
              <span className="font-medium">
                {t(`threads.admin.events.${event.event_type}`)}
              </span>
              <span>
                {t("threads.admin.events.by", {
                  label: t(`threads.labels.${event.author_label}`),
                  id: event.actor_account_id,
                })}
              </span>
              <time dateTime={event.created_at}>
                {formatDateTime(event.created_at)}
              </time>
            </li>
          ))}
        </ol>
      )}
      {query.hasNextPage && (
        <Button
          type="button"
          variant="outline"
          onClick={() => void query.fetchNextPage()}
        >
          {t("threads.list.loadMore")}
        </Button>
      )}
    </section>
  );
}
