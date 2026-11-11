import { useTranslation } from "react-i18next";

import type { NoteTier } from "@/lib/candidateFile/candidateFileApi";

const TONE: Record<NoteTier, string> = {
  AI_Usable: "bg-secondary text-secondary-foreground",
  Human_Only: "bg-destructive/10 text-destructive",
};

/** States, in the UI language, whether AI may use the note. */
export function NoteTierBadge({ tier }: { tier: NoteTier }) {
  const { t } = useTranslation();
  return (
    <span
      data-testid="note-tier"
      className={`self-start rounded-md px-2 py-0.5 text-sm ${TONE[tier]}`}
    >
      {t(`notes.tier.${tier}`)}
    </span>
  );
}
