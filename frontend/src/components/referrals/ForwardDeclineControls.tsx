import { Ban, Forward } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ConfirmDialog } from "@/components/patterns/ConfirmDialog";
import { useToast } from "@/components/patterns/toastContext";
import { Button } from "@/components/ui/button";
import { referralErrorKey } from "@/lib/referrals/errors";
import type { ReferralStatus } from "@/lib/referrals/schemas";
import {
  useDeclineReferralRequest,
  useForwardReferralRequest,
} from "@/lib/referrals/useAdminReferralRequests";

/**
 * HL's Forward and Decline, each behind a confirmation step (12.8). Forward is
 * enabled only while the request is ``Requested``; Decline while it is
 * ``Requested`` or ``Sent_To_Referrer``; both are disabled in a terminal status,
 * mirroring the Referral_Transition_Table. Both are disabled while either is in
 * flight (12.4). A rejection closes the step, says why, and the request reloads
 * (12.13).
 */
export function ForwardDeclineControls({
  requestId,
  status,
}: {
  requestId: string;
  status: ReferralStatus;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const forward = useForwardReferralRequest();
  const decline = useDeclineReferralRequest();
  const [errorKey, setErrorKey] = useState<string | null>(null);
  const busy = forward.isPending || decline.isPending;
  const canForward = status === "Requested";
  const canDecline = status === "Requested" || status === "Sent_To_Referrer";

  const run = (which: "forward" | "decline") => {
    setErrorKey(null);
    const mutation = which === "forward" ? forward : decline;
    mutation.mutate(requestId, {
      onSuccess: () =>
        toast({
          message: t(
            which === "forward"
              ? "referrals.admin.forwarded"
              : "referrals.admin.declined",
          ),
        }),
      onError: (error) => setErrorKey(referralErrorKey(error)),
    });
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap gap-2">
        <ConfirmDialog
          trigger={
            <Button
              data-testid="forward-referral"
              disabled={!canForward || busy}
              aria-busy={forward.isPending || undefined}
            >
              <Forward
                aria-hidden="true"
                data-icon="inline-start"
                className="rtl:-scale-x-100"
              />
              {forward.isPending
                ? t("referrals.admin.forwarding")
                : t("referrals.admin.forward")}
            </Button>
          }
          title={t("referrals.admin.forwardTitle")}
          description={t("referrals.admin.forwardBody")}
          actionLabel={t("referrals.admin.forwardAction")}
          onConfirm={() => run("forward")}
        />
        <ConfirmDialog
          trigger={
            <Button
              variant="outline"
              data-testid="decline-referral"
              disabled={!canDecline || busy}
              aria-busy={decline.isPending || undefined}
            >
              <Ban aria-hidden="true" data-icon="inline-start" />
              {decline.isPending
                ? t("referrals.admin.declining")
                : t("referrals.admin.decline")}
            </Button>
          }
          title={t("referrals.admin.declineTitle")}
          description={t("referrals.admin.declineBody")}
          actionLabel={t("referrals.admin.declineAction")}
          onConfirm={() => run("decline")}
          destructive
        />
      </div>
      {errorKey && (
        <p role="alert" className="text-destructive text-sm">
          {t(errorKey)}
        </p>
      )}
    </div>
  );
}
