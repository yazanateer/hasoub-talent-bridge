import { useParams } from "react-router";

import { ThreadPageFrame } from "@/components/threads/ThreadPageFrame";
import { ThreadView } from "@/components/threads/ThreadView";
import { adminCandidateFilePath } from "@/lib/candidates/paths";
import {
  useCandidateThread,
  usePostCandidateMessage,
} from "@/lib/threads/useCandidateThreads";

/**
 * One Candidate_Thread for HL (threads 22.4 to 22.6, 22.9): every Message with its
 * label and, for HL Messages, the author's account id; following pages on request;
 * polling while open; the Candidate-visibility notice beside the reply form.
 */
export function AdminCandidateThreadPage() {
  const { recordId = "", threadId = "" } = useParams();
  const scope = { kind: "admin", recordId } as const;
  const view = useCandidateThread(scope, threadId);
  const post = usePostCandidateMessage(scope, threadId, view.addPosted);
  return (
    <ThreadPageFrame
      subject={view.thread?.subject}
      fallbackTitleKey="pageTitles.adminCandidateThread"
    >
      <ThreadView
        headerless
        query={view.query}
        subject={view.thread?.subject}
        messages={view.messages}
        pollFailed={view.pollFailed}
        backTo={adminCandidateFilePath(recordId)}
        onPost={(input) => post.mutateAsync(input)}
        postError={post.error ?? undefined}
        candidateNotice
        manualPaging
      />
    </ThreadPageFrame>
  );
}

export default AdminCandidateThreadPage;
