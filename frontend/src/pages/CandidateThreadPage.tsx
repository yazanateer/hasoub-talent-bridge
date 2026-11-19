import { useParams } from "react-router";

import { ThreadView } from "@/components/threads/ThreadView";
import { CANDIDATE_FILE_PATH } from "@/lib/candidates/paths";
import {
  useCandidateThread,
  usePostCandidateMessage,
} from "@/lib/threads/useCandidateThreads";

const SELF = { kind: "self" } as const;

/** One of the Candidate's own Threads, polled while open (threads 21.2, 21.5, 24.10). */
export function CandidateThreadPage() {
  const { threadId = "" } = useParams();
  const view = useCandidateThread(SELF, threadId);
  const post = usePostCandidateMessage(SELF, threadId, view.addPosted);
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-6 p-4 sm:p-6">
      <ThreadView
        query={view.query}
        subject={view.thread?.subject}
        messages={view.messages}
        pollFailed={view.pollFailed}
        backTo={CANDIDATE_FILE_PATH}
        onPost={(input) => post.mutateAsync(input)}
        postError={post.error ?? undefined}
      />
    </main>
  );
}

export default CandidateThreadPage;
