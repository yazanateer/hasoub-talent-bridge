import { useTranslation } from "react-i18next";

import { EvidenceText } from "@/components/EvidenceText";
import type { Explanation } from "@/lib/matching/matchingApi";

/** Match_Explanation: the reason, then Strengths, Gaps and Uncertainties. */
export function ExplanationList({ explanation }: { explanation: Explanation }) {
  const { t } = useTranslation();
  const { reason, strengths, gaps, uncertainties } = explanation;
  return (
    <div data-testid="match-explanation" className="flex flex-col gap-3">
      <p className="whitespace-pre-line">{reason}</p>
      {strengths.length > 0 && (
        <section className="flex flex-col gap-1">
          <h4 className="font-medium">{t("matching.explanation.strengths")}</h4>
          <ul className="list-disc ps-5">
            {strengths.map((strength) => (
              <li key={strength.requirement}>
                <span>{strength.requirement}</span>{" "}
                <EvidenceText evidence={strength.evidence} />
              </li>
            ))}
          </ul>
        </section>
      )}
      {gaps.length > 0 && (
        <section className="flex flex-col gap-1">
          <h4 className="font-medium">{t("matching.explanation.gaps")}</h4>
          <ul className="list-disc ps-5">
            {gaps.map((gap) => (
              <li key={gap.requirement}>
                {t(`matching.explanation.gap.${gap.severity}`, {
                  requirement: gap.requirement,
                })}
              </li>
            ))}
          </ul>
        </section>
      )}
      {uncertainties.length > 0 && (
        <section className="flex flex-col gap-1">
          <h4 className="font-medium">
            {t("matching.explanation.uncertainties")}
          </h4>
          <ul className="list-disc ps-5">
            {uncertainties.map((item) => (
              <li key={item.requirement}>
                <span>{item.requirement}</span>{" "}
                <EvidenceText evidence={item.evidence} />
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
