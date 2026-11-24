import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { ThreadList } from "@/components/threads/ThreadList";
import { ThreadStartForm } from "@/components/threads/ThreadStartForm";
import { Button } from "@/components/ui/button";
import { threadErrorKey } from "@/lib/threads/errors";
import { adminCandidateThreadPath } from "@/lib/threads/paths";
import {
  useCandidateThreads,
  useStartCandidateThread,
} from "@/lib/threads/useCandidateThreads";
import { THREADS_ANCHOR } from "@/lib/candidates/paths";

interface AdminCandidateThreadsPanelProps {
  recordId: string;
}

/**
 * Every Candidate_Thread of the record, newest last-Message first, with the start
 * action and the Candidate-visibility notice beside the form (threads 22.1, 22.2,
 * 22.5, 22.8). Rendered only on the HL_Admin route; the server enforces access.
 */
export function AdminCandidateThreadsPanel({
  recordId,
}: AdminCandidateThreadsPanelProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const scope = { kind: "admin", recordId } as const;
  const { query, threads } = useCandidateThreads(scope);
  const start = useStartCandidateThread(scope);
  const [starting, setStarting] = useState(false);
  const threadPath = (threadId: string) =>
    adminCandidateThreadPath(recordId, threadId);

  return (
    <section
      id={THREADS_ANCHOR}
      className="flex min-w-0 scroll-mt-20 flex-col gap-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">
          {t("threads.admin.panelTitle")}
        </h2>
        {!starting && threads !== undefined && threads.length > 0 && (
          <Button type="button" onClick={() => setStarting(true)}>
            {t("threads.list.start")}
          </Button>
        )}
      </div>
      {starting && (
        <ThreadStartForm
          id="admin-candidate-thread-start"
          candidateNotice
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
        threads={threads}
        isLoading={query.isPending}
        isError={query.isError}
        onRetry={() => void query.refetch()}
        threadPath={threadPath}
        onStart={starting ? undefined : () => setStarting(true)}
        onLoadMore={
          query.hasNextPage ? () => void query.fetchNextPage() : undefined
        }
      />
    </section>
  );
}
