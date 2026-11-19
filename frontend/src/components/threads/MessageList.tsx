import { useTranslation } from "react-i18next";

import { MessageItem } from "@/components/threads/MessageItem";
import type { AnyThreadMessage } from "@/lib/threads/schemas";

interface MessageListProps {
  messages: readonly AnyThreadMessage[];
}

/** A Thread's Messages in server order (ascending position, threads 2.3). */
export function MessageList({ messages }: MessageListProps) {
  const { t } = useTranslation();
  if (messages.length === 0) {
    return <p>{t("threads.view.noMessages")}</p>;
  }
  return (
    <ol className="flex min-w-0 flex-col gap-3">
      {messages.map((message) => (
        <MessageItem key={message.id} message={message} />
      ))}
    </ol>
  );
}
