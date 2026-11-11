import { useTranslation } from "react-i18next";

import { EvidenceText } from "@/components/EvidenceText";
import type { CvGuidance } from "@/lib/matching/matchingApi";

/** CV_Guidance: prioritised improvements, each with why it matters. */
export function GuidanceList({ guidance }: { guidance: CvGuidance }) {
  const { t } = useTranslation();
  const items = [...guidance.items].sort((a, b) => a.priority - b.priority);
  return (
    <div data-testid="cv-guidance" className="flex flex-col gap-2">
      {guidance.stale && (
        <p className="text-muted-foreground text-sm">
          {t("matching.guidance.updating")}
        </p>
      )}
      {items.length === 0 ? (
        <p className="text-muted-foreground">{t("matching.guidance.empty")}</p>
      ) : (
        <ol className="flex list-decimal flex-col gap-2 ps-5">
          {items.map((item) => (
            <li key={`${item.priority}-${item.title}`}>
              <p className="font-medium">{item.title}</p>
              <p>{t("matching.guidance.why", { why: item.why })}</p>
              {item.evidence && <EvidenceText evidence={item.evidence} />}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
