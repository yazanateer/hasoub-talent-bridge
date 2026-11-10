import { useTranslation } from "react-i18next";

import type { Evidence } from "@/lib/matching/matchingApi";

/** The confirmed detail a statement rests on, quoted as stored. */
export function EvidenceText({ evidence }: { evidence: Evidence }) {
  const { t } = useTranslation();
  return (
    <span className="text-muted-foreground text-sm">
      {t("matching.evidence", { snippet: evidence.snippet })}
    </span>
  );
}
