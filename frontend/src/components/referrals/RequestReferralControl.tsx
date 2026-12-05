import { HandHelping } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ConfirmDialog } from "@/components/patterns/ConfirmDialog";
import { Button } from "@/components/ui/button";
import { referralErrorKey } from "@/lib/referrals/errors";
import { useCreateReferralRequest } from "@/lib/referrals/useCandidateReferralRequests";

/**
 * "Request referral" behind a confirmation step that says HL reviews first, that
 * the full name may be shared with the Referrer, and that the application is
 * still made on the company's site (12.2). Nothing is sent before confirm (12.3);
 * the control is disabled while the request is in flight (12.4). A rejection is
 * shown by kind and the request reloads (12.13).
 */
export function RequestReferralControl({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const create = useCreateReferralRequest();
  const [errorKey, setErrorKey] = useState<string | null>(null);

  const confirm = () => {
    setErrorKey(null);
    create.mutate(jobId, {
      onError: (error) => setErrorKey(referralErrorKey(error)),
    });
  };

  return (
    <div className="flex flex-col items-start gap-2">
      <ConfirmDialog
        trigger={
          <Button
            variant="outline"
            disabled={create.isPending}
            aria-busy={create.isPending || undefined}
            data-testid="request-referral"
          >
            <HandHelping aria-hidden="true" data-icon="inline-start" />
            {create.isPending
              ? t("referrals.request.requesting")
              : t("referrals.request.button")}
          </Button>
        }
        title={t("referrals.request.confirmTitle")}
        description={
          <span className="flex flex-col gap-2">
            <span>{t("referrals.request.confirmHlReview")}</span>
            <span>{t("referrals.request.confirmNameShared")}</span>
            <span>{t("referrals.request.confirmApplySeparately")}</span>
          </span>
        }
        actionLabel={t("referrals.request.confirmAction")}
        onConfirm={confirm}
      />
      {errorKey && (
        <p role="alert" className="text-destructive text-sm">
          {t(errorKey)}
        </p>
      )}
    </div>
  );
}
