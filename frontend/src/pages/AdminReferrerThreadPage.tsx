import { useParams } from "react-router";

import { ThreadEventsList } from "@/components/threads/ThreadEventsList";
import { ThreadView } from "@/components/threads/ThreadView";
import { ADMIN_JOBS_PATH } from "@/lib/jobs/paths";
import { adminReferrerAccountPath } from "@/lib/threads/paths";
import {
  usePostReferrerMessage,
  useReferrerThread,
} from "@/lib/threads/useReferrerThreads";

/**
 * One Referrer_Thread for HL (threads 22.3, 22.4, 22.6, 13.5): Messages with the
 * HL author's account id, following pages on request, polling, the reply form
 * (no Candidate-visibility notice on Referrer forms, 22.5) and the event log.
 */
export function AdminReferrerThreadPage() {
  const { threadId = "" } = useParams();
  const view = useReferrerThread("admin", threadId);
  const post = usePostReferrerMessage("admin", threadId, view.addPosted);
  const owner =
    view.thread && "referrer_account_id" in view.thread
      ? String(view.thread.referrer_account_id)
      : undefined;
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 p-4 sm:p-6">
      <ThreadView
        query={view.query}
        subject={view.thread?.subject}
        messages={view.messages}
        pollFailed={view.pollFailed}
        backTo={owner ? adminReferrerAccountPath(owner) : ADMIN_JOBS_PATH}
        onPost={(input) => post.mutateAsync(input)}
        postError={post.error ?? undefined}
        manualPaging
      />
      {view.query.isSuccess && <ThreadEventsList threadId={threadId} />}
    </main>
  );
}

export default AdminReferrerThreadPage;
