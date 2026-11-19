import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { ThreadList } from "@/components/threads/ThreadList";
import { ThreadStartForm } from "@/components/threads/ThreadStartForm";
import { Button } from "@/components/ui/button";
import { threadErrorKey } from "@/lib/threads/errors";
import type { ReferrerThreadAnchor } from "@/lib/threads/referrerThreadsApi";
import type { ThreadSummary } from "@/lib/threads/schemas";
import {
  useReferrerThreads,
  useStartReferrerThread,
} from "@/lib/threads/useReferrerThreads";

interface ReferrerThreadsSectionProps {
  title: string;
  /** Where the list is read from and where a new Thread is started. */
  anchor: ReferrerThreadAnchor;
  threadPath: (threadId: string) => string;
  /** Start actions render only for an Approved Referrer, or for HL (23.5, 23.7). */
  canStart: boolean;
  /** Narrows the list, e.g. to account-attached Threads only (23.2). */
  filter?: (thread: ThreadSummary) => boolean;
  /** Shown under the title when the viewer cannot write, e.g. not yet approved. */
  notice?: string;
}

/**
 * A list of Referrer_Threads with an optional start form (threads 22.3, 23.1, 23.2,
 * 23.5, 23.7, 23.8). No Candidate data and no control to address a Candidate or
 * another Referrer is ever rendered (23.6). A forbidden start because the Referrer
 * is not approved keeps the text and shows the approval notice (23.8).
 */
export function ReferrerThreadsSection({
  title,
  anchor,
  threadPath,
  canStart,
  filter,
  notice,
}: ReferrerThreadsSectionProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { query, threads } = useReferrerThreads(anchor);
  const start = useStartReferrerThread(anchor);
  const [starting, setStarting] = useState(false);
  const shown = filter && threads ? threads.filter(filter) : threads;

  return (
    <section className="flex min-w-0 flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">{title}</h2>
        {canStart && !starting && shown !== undefined && shown.length > 0 && (
          <Button type="button" onClick={() => setStarting(true)}>
            {t("threads.list.start")}
          </Button>
        )}
      </div>
      {notice && (
        <p
          data-testid="referrer-not-approved"
          className="bg-muted rounded-lg p-2 text-sm"
        >
          {notice}
        </p>
      )}
      {canStart && starting && (
        <ThreadStartForm
          id={`referrer-thread-start-${anchor.kind}`}
          onCancel={() => setStarting(false)}
          error={
            start.error ? (
              <p role="alert" className="text-destructive text-sm">
                {t(threadErrorKey(start.error))}
              </p>
            ) : null
          }
          onSubmit={async (input) => {
            const created = await start.mutateAsync(input);
            setStarting(false);
            void navigate(threadPath(created.thread.id));
          }}
        />
      )}
      <ThreadList
        threads={shown}
        isLoading={query.isPending}
        isError={query.isError}
        onRetry={() => void query.refetch()}
        threadPath={threadPath}
        onStart={canStart && !starting ? () => setStarting(true) : undefined}
        onLoadMore={
          query.hasNextPage ? () => void query.fetchNextPage() : undefined
        }
      />
    </section>
  );
}
