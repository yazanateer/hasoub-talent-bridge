import { cn } from "cn";
import { useTranslation } from "react-i18next";

import {
  STATUS_STYLES,
  type StatusKind,
  type StatusStyle,
  type StatusValues,
  statusClasses,
  statusLabelKey,
} from "@/lib/status/statusStyles";

interface StatusBadgeProps<K extends StatusKind> {
  kind: K;
  value: StatusValues[K];
  testId?: string;
  className?: string;
}

/**
 * A state shown as text plus a decorative icon on a tinted pill (requirement
 * 9.6). The text carries the meaning; colour and icon only support it (10.10).
 */
export function StatusBadge<K extends StatusKind>({
  kind,
  value,
  testId,
  className,
}: StatusBadgeProps<K>) {
  const { t } = useTranslation();
  const style = (STATUS_STYLES[kind] as Record<string, StatusStyle>)[value];
  const Icon = style.icon;
  return (
    <span
      data-testid={testId}
      data-status={value}
      data-kind={kind}
      className={cn(
        "inline-flex w-fit items-center gap-1 rounded-full border border-transparent px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        statusClasses(style),
        className,
      )}
    >
      <Icon aria-hidden="true" className="size-3.5 shrink-0" />
      {t(statusLabelKey(kind, value))}
    </span>
  );
}
