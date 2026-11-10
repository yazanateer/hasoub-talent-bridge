import { useTranslation } from "react-i18next";

import { BandBadge } from "@/components/BandBadge";
import { EvidenceText } from "@/components/EvidenceText";
import type { SearchExplanation as Explanation } from "@/lib/matching/matchingApi";

/** Why a candidate matched: the Filters satisfied and the confirmed facts. */
export function SearchExplanation({
  explanation,
}: {
  explanation: Explanation;
}) {
  const { t } = useTranslation();
  const { matched_filters, matched_facts, job_band } = explanation;
  return (
    <div data-testid="search-explanation" className="flex flex-col gap-1">
      {job_band && (
        <p>
          <span className="font-medium">{t("matching.search.jobBand")}</span>{" "}
          <BandBadge band={job_band} />
        </p>
      )}
      {matched_filters.length > 0 && (
        <p>
          <span className="font-medium">
            {t("matching.search.matchedFilters")}
          </span>{" "}
          {matched_filters
            .map((name) =>
              t(`matching.search.filters.${name}`, { defaultValue: name }),
            )
            .join(", ")}
        </p>
      )}
      {matched_facts.length > 0 && (
        <div>
          <p className="font-medium">{t("matching.search.matchedFacts")}</p>
          <ul className="list-disc ps-5">
            {matched_facts.map((fact) => (
              <li key={`${fact.kind}-${fact.key}`}>
                <EvidenceText evidence={fact} />
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
