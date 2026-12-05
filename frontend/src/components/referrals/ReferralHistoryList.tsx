import { useTranslation } from "react-i18next";

import { formatDateTime } from "@/components/jobs/format";
import type {
  ReferralActorKind,
  ReferralStatus,
} from "@/lib/referrals/schemas";

/** One history entry; the HL_Admin view adds the previous status and actor id. */
export interface ReferralHistoryEntry {
  from_status?: ReferralStatus | null;
  to_status: ReferralStatus;
  actor_kind: ReferralActorKind;
  actor_account_id?: string;
  created_at: string;
}

/**
 * A request's history, oldest first, in the list pattern of the application
 * timeline. The Candidate sees status, actor Role and time only (4.4, 12.6);
 * ``full`` adds the previous status and actor id for HL (4.3, 12.8).
 */
export function ReferralHistoryList({
  entries,
  full = false,
  audience = "staff",
}: {
  entries: readonly ReferralHistoryEntry[];
  full?: boolean;
  audience?: "candidate" | "staff";
}) {
  const { t, i18n } = useTranslation();
  const statusLabel = (status: ReferralStatus) =>
    audience === "candidate" && status === "Requested"
      ? t("referrals.status.requestedCandidate")
      : t(`referrals.status.${status}`);
  return (
    <div className="w-full overflow-x-auto">
      <table className="w-full text-start text-sm">
        <caption className="mb-2 text-start font-semibold">
          {t("referrals.history.title")}
        </caption>
        <thead>
          <tr className="border-b">
            {full && (
              <th scope="col" className="py-1 pe-3 text-start font-medium">
                {t("referrals.history.from")}
              </th>
            )}
            <th scope="col" className="py-1 pe-3 text-start font-medium">
              {t("referrals.history.to")}
            </th>
            <th scope="col" className="py-1 pe-3 text-start font-medium">
              {t("referrals.history.actor")}
            </th>
            <th scope="col" className="py-1 text-start font-medium">
              {t("referrals.history.when")}
            </th>
          </tr>
        </thead>
        <tbody>
          {entries.map((entry, index) => (
            <tr
              key={`${entry.created_at}-${index}`}
              data-testid="referral-history-entry"
              className="border-b last:border-b-0"
            >
              {full && (
                <td className="py-1 pe-3">
                  {entry.from_status
                    ? statusLabel(entry.from_status)
                    : t("referrals.history.created")}
                </td>
              )}
              <td className="py-1 pe-3">{statusLabel(entry.to_status)}</td>
              <td className="py-1 pe-3">
                <span className="flex flex-wrap items-center gap-2">
                  {t(`referrals.history.actorKind.${entry.actor_kind}`)}
                  {full && entry.actor_account_id && (
                    <span dir="ltr" className="font-mono text-xs break-all">
                      {entry.actor_account_id}
                    </span>
                  )}
                </span>
              </td>
              <td className="py-1">
                <time dateTime={entry.created_at}>
                  {formatDateTime(entry.created_at, i18n.language)}
                </time>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
