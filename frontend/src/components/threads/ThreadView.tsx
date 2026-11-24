import type { UseInfiniteQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { MessageList } from "@/components/threads/MessageList";
import { ThreadNotFound } from "@/components/threads/ThreadNotFound";
import { ThreadReplyForm } from "@/components/threads/ThreadReplyForm";
import { Button } from "@/components/ui/button";
import { threadErrorKey, threadErrorKind } from "@/lib/threads/errors";
import type { AnyThreadMessage, PostMessageInput } from "@/lib/threads/schemas";

interface ThreadViewProps {
  /** The page shows the subject and breadcrumbs itself (PageHeader). */
  headerless?: boolean;
  query: Pick<
    UseInfiniteQueryResult,
    | "isPending"
    | "isError"
    | "error"
    | "refetch"
    | "hasNextPage"
    | "fetchNextPage"
    | "isFetchingNextPage"
  >;
  subject: string | undefined;
  messages: readonly AnyThreadMessage[];
  pollFailed: boolean;
  backTo: string;
  /** Absent when the viewer may not post: no reply form is rendered (23.5). */
  onPost?: (input: PostMessageInput) => Promise<unknown>;
  postError?: unknown;
  /** HL forms on a Candidate_Thread carry the visibility notice (22.5). */
  candidateNotice?: boolean;
  /** HL loads following pages on request; others load them all (21.2, 22.4). */
  manualPaging?: boolean;
  /** Rendered in place of the reply form, e.g. the not-approved notice. */
  replyNotice?: ReactNode;
  /** Keeps the form and its text but disables send (23.8). */
  replyDisabled?: boolean;
}

/**
 * One open Thread: subject, Messages in order, polling status and the reply form.
 * A failed load shows no Message from that response (22.9); a not-found shows a
 * view that does not reveal whether the Thread exists (24.12). After a post is
 * answered with not-found the Thread is gone: send is disabled, text kept (22.9).
 */
export function ThreadView({
  query,
  subject,
  messages,
  pollFailed,
  backTo,
  onPost,
  postError,
  candidateNotice = false,
  manualPaging = false,
  replyNotice,
  replyDisabled = false,
  headerless = false,
}: ThreadViewProps) {
  const { t } = useTranslation();
  if (query.isPending) {
    return <p role="status">{t("threads.view.loading")}</p>;
  }
  if (query.isError) {
    if (threadErrorKind(query.error) === "notFound") {
      return <ThreadNotFound backTo={backTo} />;
    }
    return (
      <div role="alert" className="flex flex-col items-start gap-2">
        <p className="text-destructive">{t("threads.view.loadFailed")}</p>
        <Button
          type="button"
          variant="outline"
          onClick={() => void query.refetch()}
        >
          {t("threads.view.retry")}
        </Button>
      </div>
    );
  }
  const gone =
    postError !== undefined && threadErrorKind(postError) === "notFound";
  const postFailure =
    postError === undefined ? null : (
      <p role="alert" className="text-destructive text-sm">
        {t(gone ? "threads.errors.gone" : threadErrorKey(postError))}
      </p>
    );
  return (
    <section className="flex min-w-0 flex-col gap-4">
      {!headerless && (
        <>
          <Link
            to={backTo}
            className="text-primary text-sm underline-offset-4 hover:underline"
          >
            {t("threads.view.back")}
          </Link>
          <h2
            dir="auto"
            className="text-start text-xl font-semibold break-words"
          >
            {subject}
          </h2>
        </>
      )}
      {pollFailed && (
        <p role="status" className="text-muted-foreground text-sm">
          {t("threads.view.pollFailed")}
        </p>
      )}
      <MessageList messages={messages} />
      {query.isFetchingNextPage && (
        <p role="status">{t("threads.view.loadingMore")}</p>
      )}
      {manualPaging && query.hasNextPage && !query.isFetchingNextPage && (
        <Button
          type="button"
          variant="outline"
          onClick={() => void query.fetchNextPage()}
        >
          {t("threads.view.loadMore")}
        </Button>
      )}
      {replyNotice}
      {onPost && (
        <ThreadReplyForm
          id="thread-reply"
          onSubmit={onPost}
          candidateNotice={candidateNotice}
          error={postFailure}
          disabled={gone || replyDisabled}
        />
      )}
    </section>
  );
}
