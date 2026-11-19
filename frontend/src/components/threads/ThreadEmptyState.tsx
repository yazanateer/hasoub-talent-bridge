import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";

interface ThreadEmptyStateProps {
  /** Omitted when the viewer may not start a Thread (e.g. a non-approved Referrer). */
  onStart?: () => void;
}

/** No Threads yet, with the start action when it is allowed (threads 21.1, 23.7). */
export function ThreadEmptyState({ onStart }: ThreadEmptyStateProps) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col items-start gap-2">
      <p>{t("threads.list.empty")}</p>
      {onStart && (
        <Button type="button" onClick={onStart}>
          {t("threads.list.start")}
        </Button>
      )}
    </div>
  );
}
