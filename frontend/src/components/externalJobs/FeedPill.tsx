import { cn } from "cn";
import type { LucideIcon } from "lucide-react";

import {
  type Emphasis,
  statusClasses,
  type Tone,
} from "@/lib/status/statusStyles";

export interface PillStyle {
  tone: Tone;
  emphasis: Emphasis;
  icon: LucideIcon;
}

/**
 * The external-job-feed state pill: a text label with a decorative icon on a
 * tinted background, the same shape as `StatusBadge`. The text carries the
 * meaning; colour and icon only support it (requirement 25.4).
 */
export function FeedPill({
  style,
  label,
  value,
  testId,
}: {
  style: PillStyle;
  label: string;
  value: string;
  testId?: string;
}) {
  const Icon = style.icon;
  return (
    <span
      data-testid={testId}
      data-status={value}
      className={cn(
        "inline-flex w-fit items-center gap-1 rounded-full border border-transparent px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        statusClasses(style),
      )}
    >
      <Icon aria-hidden="true" className="size-3.5 shrink-0" />
      {label}
    </span>
  );
}
