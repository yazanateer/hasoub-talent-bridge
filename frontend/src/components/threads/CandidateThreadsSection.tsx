import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { ThreadList } from "@/components/threads/ThreadList";
import { ThreadStartForm } from "@/components/threads/ThreadStartForm";
import { Button } from "@/components/ui/button";
import { threadErrorKey, threadErrorKind } from "@/lib/threads/errors";
import { candidateThreadPath } from "@/lib/threads/paths";
import {
  useCandidateThreads,
  useStartCandidateThread,
} from "@/lib/threads/useCandidateThreads";

const SELF = { kind: "self" } as const;

/**
 * The Threads section of the Candidate's own file (threads 21.1, 21.3, 21.11,
 * 21.12): the Candidate's Threads in server order, the start form, and the
 * "not available yet" state when there is no Candidate_Record. No admin control
 * and no HL identity is shown (21.9).
 */
export function CandidateThreadsSection() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { query, threads } = useCandidateThreads(SELF);
  const start = useStartCandidateThread(SELF);
  const [starting, setStarting] = useState(false);

  if (query.isError && threadErrorKind(query.error) === "notFound") {
    return (
      <section className="flex flex-col gap-2">
        <h2 className="text-lg font-semibold">
          {t("threads.candidate.sectionTitle")}
        </h2>
        <p>{t("threads.candidate.notAvailable")}</p>
      </section>
    );
  }

  return (
    <section className="flex min-w-0 flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">
          {t("threads.candidate.sectionTitle")}
        </h2>
        {!starting && threads !== undefined && threads.length > 0 && (
          <Button type="button" onClick={() => setStarting(true)}>
            {t("threads.list.start")}
          </Button>
        )}
      </div>
      {starting && (
        <ThreadStartForm
          id="candidate-thread-start"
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
            void navigate(candidateThreadPath(created.thread.id));
          }}
        />
      )}
      <ThreadList
        threads={threads}
        isLoading={query.isPending}
        isError={query.isError}
        onRetry={() => void query.refetch()}
        threadPath={candidateThreadPath}
        onStart={starting ? undefined : () => setStarting(true)}
        onLoadMore={
          query.hasNextPage ? () => void query.fetchNextPage() : undefined
        }
      />
    </section>
  );
}
