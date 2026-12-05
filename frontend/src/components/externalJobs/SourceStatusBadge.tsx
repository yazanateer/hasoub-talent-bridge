import { CircleCheck, CirclePause, Hourglass } from "lucide-react";
import { useTranslation } from "react-i18next";

import { FeedPill, type PillStyle } from "@/components/externalJobs/FeedPill";
import type { ExternalSource } from "@/lib/externalJobs/externalJobsApi";
import {
  type SourceStatus,
  sourceStatus,
} from "@/lib/externalJobs/sourceStatus";

const STYLES: Record<SourceStatus, PillStyle> = {
  enabled: { tone: "positive", emphasis: "soft", icon: CircleCheck },
  disabled: { tone: "neutral", emphasis: "dashed", icon: CirclePause },
  awaiting_approval: { tone: "neutral", emphasis: "outline", icon: Hourglass },
};

export function SourceStatusBadge({ source }: { source: ExternalSource }) {
  const { t } = useTranslation();
  const status = sourceStatus(source);
  return (
    <FeedPill
      style={STYLES[status]}
      value={status}
      label={t(`externalJobs.sourceStatus.${status}`)}
      testId="source-status"
    />
  );
}
