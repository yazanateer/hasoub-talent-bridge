import {
  CircleAlert,
  CircleCheck,
  CircleX,
  Ban,
  Hourglass,
  LoaderCircle,
  ShieldAlert,
  TriangleAlert,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import { FeedPill, type PillStyle } from "@/components/externalJobs/FeedPill";
import type {
  IngestionRunOutcome,
  SourceRunOutcome,
} from "@/lib/externalJobs/externalJobsApi";

type Outcome = SourceRunOutcome | IngestionRunOutcome | "running";

const STYLES: Record<Outcome, PillStyle> = {
  succeeded: { tone: "positive", emphasis: "soft", icon: CircleCheck },
  partial: { tone: "accent", emphasis: "soft", icon: CircleAlert },
  failed: { tone: "danger", emphasis: "soft", icon: CircleX },
  running: { tone: "accent", emphasis: "outline", icon: LoaderCircle },
  skipped_not_approved: {
    tone: "neutral",
    emphasis: "outline",
    icon: Hourglass,
  },
  blocked_url: { tone: "danger", emphasis: "outline", icon: Ban },
  blocked_by_robots: { tone: "neutral", emphasis: "dashed", icon: Ban },
  rate_limited: { tone: "neutral", emphasis: "soft", icon: Hourglass },
  access_denied: { tone: "danger", emphasis: "dashed", icon: ShieldAlert },
  malformed_response: { tone: "danger", emphasis: "soft", icon: CircleAlert },
  suspicious: { tone: "accent", emphasis: "outline", icon: TriangleAlert },
};

/** An Ingestion_Run or Source_Run outcome, as text with an icon (23.5, 25.4). */
export function RunOutcomeBadge({ outcome }: { outcome: Outcome | null }) {
  const { t } = useTranslation();
  const value = outcome ?? "running";
  return (
    <FeedPill
      style={STYLES[value]}
      value={value}
      label={t(`externalJobs.outcome.${value}`)}
      testId="run-outcome"
    />
  );
}
