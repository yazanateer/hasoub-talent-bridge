import { useTranslation } from "react-i18next";

import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";
import type { AnyThreadMessage } from "@/lib/threads/schemas";

interface MessageItemProps {
  message: AnyThreadMessage;
}

/**
 * One Message. The localized Author_Label and the timestamp follow the active
 * language's direction; the body takes its direction from its own content and is
 * plain text with line breaks kept, never parsed as markup (threads 24.3, 24.9).
 * The author's Account_Identifier appears only when the Admin view supplied it.
 */
export function MessageItem({ message }: MessageItemProps) {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  return (
    <li
      data-testid="thread-message"
      data-position={message.position}
      className="flex min-w-0 flex-col gap-1 rounded-lg border p-3"
    >
      <p className="text-muted-foreground flex flex-wrap gap-x-2 text-sm">
        <span className="text-foreground font-medium">
          {t(`threads.labels.${message.author_label}`)}
        </span>
        {message.author_account_id !== undefined && (
          <span data-testid="message-author-id">
            {t("threads.view.author", { id: message.author_account_id })}
          </span>
        )}
        <time dateTime={message.created_at}>
          {formatDateTime(message.created_at)}
        </time>
      </p>
      <p
        dir="auto"
        data-testid="message-body"
        className="text-start break-words whitespace-pre-wrap"
      >
        {message.body}
      </p>
    </li>
  );
}
