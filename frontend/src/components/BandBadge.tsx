import { useTranslation } from "react-i18next";

import type { Band } from "@/lib/matching/matchingApi";

const TONE: Record<Band, string> = {
  Recommended: "bg-primary text-primary-foreground",
  Possible_Fit: "bg-secondary text-secondary-foreground",
  Stretch: "bg-muted text-foreground",
};

/** The Band label of a Suitability_Score. A label only, never a verdict. */
export function BandBadge({ band }: { band: Band }) {
  const { t } = useTranslation();
  return (
    <span
      data-testid="band-badge"
      className={`inline-block rounded-md px-2 py-0.5 text-sm ${TONE[band]}`}
    >
      {t(`matching.bands.${band}`)}
    </span>
  );
}
