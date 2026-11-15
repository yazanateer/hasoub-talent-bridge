import { useTranslation } from "react-i18next";

import type { ApprovalState } from "@/lib/referrers/referrersApi";

const TONE: Record<ApprovalState, string> = {
  Pending_Approval: "bg-muted text-foreground",
  Approved: "bg-primary/10 text-primary",
  Declined: "bg-destructive/10 text-destructive",
};

export function ApprovalStateBadge({ state }: { state: ApprovalState }) {
  const { t } = useTranslation();
  return (
    <span
      data-testid="approval-state"
      className={`inline-flex w-fit rounded-md px-2 py-0.5 text-sm font-medium ${TONE[state]}`}
    >
      {t(`referrer.state.${state}`)}
    </span>
  );
}
