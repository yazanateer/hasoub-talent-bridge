import { useParams } from "react-router";

import { ThreadPageFrame } from "@/components/threads/ThreadPageFrame";
import { ThreadView } from "@/components/threads/ThreadView";
import { CANDIDATE_THREADS_PATH } from "@/lib/threads/paths";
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
    <ThreadPageFrame
      subject={view.thread?.subject}
      fallbackTitleKey="pageTitles.candidateThread"
    >
      <ThreadView
        headerless
        query={view.query}
        subject={view.thread?.subject}
        messages={view.messages}
        pollFailed={view.pollFailed}
        backTo={CANDIDATE_THREADS_PATH}
        onPost={(input) => post.mutateAsync(input)}
        postError={post.error ?? undefined}
      />
    </ThreadPageFrame>
  );
}

export default CandidateThreadPage;
