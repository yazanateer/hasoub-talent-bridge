import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { ThreadStartForm } from "@/components/threads/ThreadStartForm";
import { Button } from "@/components/ui/button";
import { threadErrorKey } from "@/lib/threads/errors";
import { candidateThreadPath } from "@/lib/threads/paths";
import { useStartCandidateThread } from "@/lib/threads/useCandidateThreads";

const SELF = { kind: "self" } as const;

/**
 * Shown while a Scheduling_Request is Unresolved (threads 21.8, assumption A10):
 * the action opens an empty start form. Nothing is created until the Candidate
 * submits it.
 */
export function SchedulingThreadPrompt() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const start = useStartCandidateThread(SELF);
  const [open, setOpen] = useState(false);
  return (
    <section className="flex flex-col gap-3 rounded-lg border p-3">
      <p>{t("threads.candidate.schedulingPrompt")}</p>
      {open ? (
        <ThreadStartForm
          id="scheduling-thread-start"
          onCancel={() => setOpen(false)}
          error={
            start.error ? (
              <p role="alert" className="text-destructive text-sm">
                {t(threadErrorKey(start.error))}
              </p>
            ) : null
          }
          onSubmit={async (input) => {
            const created = await start.mutateAsync(input);
            void navigate(candidateThreadPath(created.thread.id));
          }}
        />
      ) : (
        <div>
          <Button type="button" onClick={() => setOpen(true)}>
            {t("threads.candidate.schedulingAction")}
          </Button>
        </div>
      )}
    </section>
  );
}
