import { cn } from "cn";
import { useTranslation } from "react-i18next";

import type { ReferralStatus } from "@/lib/referrals/schemas";
import {
  STATUS_STYLES,
  statusClasses,
  statusLabelKey,
} from "@/lib/status/statusStyles";

/**
 * A Referral_Status as a text label with a decorative icon on the shared status
 * pill. The text carries the meaning (12.18). For the Candidate, ``Requested``
 * reads "With HL" (assumption A1).
 */
export function ReferralStatusBadge({
  status,
  audience = "staff",
}: {
  status: ReferralStatus;
  audience?: "candidate" | "staff";
}) {
  const { t } = useTranslation();
  const style = STATUS_STYLES.referral[status];
  const Icon = style.icon;
  const label =
    audience === "candidate" && status === "Requested"
      ? t("referrals.status.requestedCandidate")
      : t(statusLabelKey("referral", status));
  return (
    <span
      data-testid="referral-status"
      data-status={status}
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
