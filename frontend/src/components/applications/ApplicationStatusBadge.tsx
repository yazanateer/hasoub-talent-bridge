import {
  CircleCheck,
  CircleDashed,
  CircleSlash,
  CircleX,
  Clock,
  Handshake,
  type LucideIcon,
  MessagesSquare,
  Send,
  Undo2,
} from "lucide-react";
import { useTranslation } from "react-i18next";

import type { ApplicationStatus } from "@/lib/applications/schemas";

const ICON: Record<ApplicationStatus, LucideIcon> = {
  Interested: CircleDashed,
  Submitted: Send,
  Interviewing: MessagesSquare,
  Offer: Handshake,
  Hired: CircleCheck,
  Rejected: CircleX,
  Withdrawn: Undo2,
  Declined_By_Candidate: CircleSlash,
  Stale: Clock,
};

const TONE: Record<ApplicationStatus, string> = {
  Interested: "bg-muted text-foreground",
  Submitted: "bg-primary/10 text-primary",
  Interviewing: "bg-primary/10 text-primary",
  Offer: "bg-primary/10 text-primary",
  Hired: "bg-primary text-primary-foreground",
  Rejected: "bg-destructive/10 text-destructive",
  Withdrawn: "bg-muted text-muted-foreground",
  Declined_By_Candidate: "bg-muted text-muted-foreground",
  Stale: "border border-dashed text-muted-foreground",
};

/**
 * An application's status as a text label with an icon. The label carries the
 * meaning; colour and icon only support it (NFR 5.2).
 */
export function ApplicationStatusBadge({
  status,
}: {
  status: ApplicationStatus;
}) {
  const { t } = useTranslation();
  const Icon = ICON[status];
  return (
    <span
      data-testid="application-status"
      data-status={status}
      className={`inline-flex w-fit items-center gap-1 rounded-md px-2 py-0.5 text-xs font-medium ${TONE[status]}`}
    >
      <Icon aria-hidden="true" className="size-3.5 shrink-0" />
      {t(`applications.status.${status}`)}
    </span>
  );
}
