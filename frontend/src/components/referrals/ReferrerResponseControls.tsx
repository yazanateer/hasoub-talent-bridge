import { Ban, BadgeCheck } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ConfirmDialog } from "@/components/patterns/ConfirmDialog";
import { useToast } from "@/components/patterns/toastContext";
import { Button } from "@/components/ui/button";
import { referralErrorKey } from "@/lib/referrals/errors";
import type { ReferralOutcome, ReferralStatus } from "@/lib/referrals/schemas";
import { useRespondToReferralRequest } from "@/lib/referrals/useReferrerReferralRequests";

/**
 * The Owning_Referrer's "Mark as referred" and "Decline", each behind a
 * confirmation step, shown only while the request is ``Sent_To_Referrer`` and
 * absent in a terminal status (12.9). Disabled while a response is in flight
 * (12.4); a rejection says why and the request reloads (12.13).
 */
export function ReferrerResponseControls({
  requestId,
  status,
}: {
  requestId: string;
  status: ReferralStatus;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const respond = useRespondToReferralRequest();
  const [errorKey, setErrorKey] = useState<string | null>(null);
  const [pendingOutcome, setPendingOutcome] = useState<ReferralOutcome | null>(
    null,
  );

  const run = (outcome: ReferralOutcome) => {
    setErrorKey(null);
    setPendingOutcome(outcome);
    respond.mutate(
      { requestId, outcome },
      {
        onSuccess: () =>
          toast({
            message: t(
              outcome === "Referred"
                ? "referrals.referrer.referred"
                : "referrals.referrer.declined",
            ),
          }),
        onError: (error) => setErrorKey(referralErrorKey(error)),
        onSettled: () => setPendingOutcome(null),
      },
    );
  };

  return (
    <div className="flex flex-col gap-3">
      {status === "Sent_To_Referrer" && (
        <div className="flex flex-wrap gap-2">
          <ConfirmDialog
            trigger={
              <Button
                data-testid="mark-referred"
                disabled={respond.isPending}
                aria-busy={pendingOutcome === "Referred" || undefined}
              >
                <BadgeCheck aria-hidden="true" data-icon="inline-start" />
                {pendingOutcome === "Referred"
                  ? t("referrals.referrer.marking")
                  : t("referrals.referrer.markReferred")}
              </Button>
            }
            title={t("referrals.referrer.referredTitle")}
            description={t("referrals.referrer.referredBody")}
            actionLabel={t("referrals.referrer.referredAction")}
            onConfirm={() => run("Referred")}
          />
          <ConfirmDialog
            trigger={
              <Button
                variant="outline"
                data-testid="referrer-decline"
                disabled={respond.isPending}
                aria-busy={pendingOutcome === "Declined" || undefined}
              >
                <Ban aria-hidden="true" data-icon="inline-start" />
                {pendingOutcome === "Declined"
                  ? t("referrals.referrer.declining")
                  : t("referrals.referrer.decline")}
              </Button>
            }
            title={t("referrals.referrer.declineTitle")}
            description={t("referrals.referrer.declineBody")}
            actionLabel={t("referrals.referrer.declineAction")}
            onConfirm={() => run("Declined")}
            destructive
          />
        </div>
      )}
      {errorKey && (
        <p role="alert" className="text-destructive text-sm">
          {t(errorKey)}
        </p>
      )}
    </div>
  );
}
