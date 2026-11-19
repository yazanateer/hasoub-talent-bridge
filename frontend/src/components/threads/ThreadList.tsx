import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { ThreadEmptyState } from "@/components/threads/ThreadEmptyState";
import { Button } from "@/components/ui/button";
import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";
import type { ThreadSummary } from "@/lib/threads/schemas";

interface ThreadListProps {
  threads: readonly ThreadSummary[] | undefined;
  isLoading: boolean;
  isError: boolean;
  onRetry: () => void;
  /** The route of one Thread. */
  threadPath: (threadId: string) => string;
  onStart?: () => void;
  /** Present when the server has a further page. */
  onLoadMore?: () => void;
}

/**
 * Threads in the order the server returned them (last Message newest first),
 * each with its subject, last-Message time and Message count (threads 21.1, 22.1).
 * Already displayed Threads stay when a refresh fails (21.10).
 */
export function ThreadList({
  threads,
  isLoading,
  isError,
  onRetry,
  threadPath,
  onStart,
  onLoadMore,
}: ThreadListProps) {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  if (threads === undefined) {
    if (isLoading) return <p role="status">{t("threads.list.loading")}</p>;
    if (isError) {
      return (
        <div role="alert" className="flex flex-col items-start gap-2">
          <p className="text-destructive">{t("threads.list.error")}</p>
          <Button type="button" variant="outline" onClick={onRetry}>
            {t("threads.list.retry")}
          </Button>
        </div>
      );
    }
    return null;
  }
  return (
    <div className="flex min-w-0 flex-col gap-3">
      {isError && (
        <p role="alert" className="text-destructive text-sm">
          {t("threads.view.pollFailed")}
        </p>
      )}
      {threads.length === 0 ? (
        <ThreadEmptyState onStart={onStart} />
      ) : (
        <ul className="flex min-w-0 flex-col gap-2">
          {threads.map((thread) => (
            <li
              key={thread.id}
              data-testid="thread-summary"
              className="min-w-0 rounded-lg border p-3"
            >
              <Link
                to={threadPath(thread.id)}
                className="flex min-w-0 flex-col gap-1 hover:underline"
              >
                <span dir="auto" className="text-start font-medium break-words">
                  {thread.subject}
                </span>
                <span className="text-muted-foreground flex flex-wrap gap-x-3 text-sm">
                  <span>
                    {t("threads.list.lastMessage", {
                      time: formatDateTime(thread.last_message_at),
                    })}
                  </span>
                  <span>
                    {t("threads.list.messageCount", {
                      count: thread.message_count,
                    })}
                  </span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {onLoadMore && (
        <Button type="button" variant="outline" onClick={onLoadMore}>
          {t("threads.list.loadMore")}
        </Button>
      )}
    </div>
  );
}
