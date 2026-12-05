import { Copy, CopyCheck } from "lucide-react";
import { useTranslation } from "react-i18next";

import { FeedPill, type PillStyle } from "@/components/externalJobs/FeedPill";
import type { DuplicateStrength } from "@/lib/externalJobs/externalJobsApi";

const STYLES: Record<DuplicateStrength, PillStyle> = {
  strong: { tone: "danger", emphasis: "soft", icon: CopyCheck },
  possible: { tone: "neutral", emphasis: "outline", icon: Copy },
};

/** A Duplicate_Flag's strength, by text and icon as well as colour (25.4). */
export function DuplicateFlagBadge({
  strength,
}: {
  strength: DuplicateStrength;
}) {
  const { t } = useTranslation();
  return (
    <FeedPill
      style={STYLES[strength]}
      value={strength}
      label={t(`externalJobs.duplicate.${strength}`)}
      testId="duplicate-flag"
    />
  );
}
