import { StatusBadge } from "@/components/patterns/StatusBadge";
import type { ApprovalState } from "@/lib/referrers/referrersApi";

export function ApprovalStateBadge({ state }: { state: ApprovalState }) {
  return <StatusBadge kind="referrer" value={state} testId="approval-state" />;
}
