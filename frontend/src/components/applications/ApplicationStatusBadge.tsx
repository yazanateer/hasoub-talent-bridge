import { StatusBadge } from "@/components/patterns/StatusBadge";
import type { ApplicationStatus } from "@/lib/applications/schemas";

/**
 * An application's status as a text label with an icon. The label carries the
 * meaning; colour and icon only support it (NFR 5.2).
 */
export function ApplicationStatusBadge({
  status,
}: {
  status: ApplicationStatus;
}) {
  return (
    <StatusBadge
      kind="application"
      value={status}
      testId="application-status"
    />
  );
}
