import { useTranslation } from "react-i18next";
import { useParams } from "react-router";

import { ThreadPageFrame } from "@/components/threads/ThreadPageFrame";
import { ThreadView } from "@/components/threads/ThreadView";
import { threadErrorKind } from "@/lib/threads/errors";
import { REFERRER_THREADS_PATH } from "@/lib/threads/paths";
import {
  usePostReferrerMessage,
  useReferrerThread,
} from "@/lib/threads/useReferrerThreads";
import { useReferrerApproved } from "@/lib/threads/useReferrerApproved";

/**
 * One Referrer_Thread for its Referrer (threads 23.3 to 23.5, 23.8): labels HL and
 * Referrer only, polling while open. A Referrer not yet approved reads the Thread
 * and sees the approval notice instead of the reply form.
 */
export function ReferrerThreadPage() {
  const { t } = useTranslation();
  const { threadId = "" } = useParams();
  const view = useReferrerThread("referrer", threadId);
  const post = usePostReferrerMessage("referrer", threadId, view.addPosted);
  const { approved } = useReferrerApproved();
  // A forbidden post because approval lapsed keeps the form and its text, with
  // the approval notice in place of the send action (23.8).
  const refused =
    post.error !== null && threadErrorKind(post.error) === "notApproved";
  return (
    <ThreadPageFrame
      subject={view.thread?.subject}
      fallbackTitleKey="pageTitles.referrerThread"
    >
      <ThreadView
        headerless
        query={view.query}
        subject={view.thread?.subject}
        messages={view.messages}
        pollFailed={view.pollFailed}
        backTo={REFERRER_THREADS_PATH}
        onPost={approved ? (input) => post.mutateAsync(input) : undefined}
        postError={post.error ?? undefined}
        replyDisabled={refused}
        replyNotice={
          approved ? undefined : (
            <p
              data-testid="referrer-not-approved"
              className="bg-muted rounded-lg p-2 text-sm"
            >
              {t("threads.referrer.notApproved")}
            </p>
          )
        }
      />
    </ThreadPageFrame>
  );
}

export default ReferrerThreadPage;
