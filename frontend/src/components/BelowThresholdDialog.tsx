import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import type { Band } from "@/lib/matching/matchingApi";

interface BelowThresholdDialogProps {
  candidateName: string;
  score: number;
  band: Band;
  busy: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}

/**
 * The soft confirmation before recommending a candidate below the Recommended
 * band. Cancelling sends nothing; the backend records the override only on
 * the confirmed request.
 */
export function BelowThresholdDialog({
  candidateName,
  score,
  band,
  busy,
  onConfirm,
  onCancel,
}: BelowThresholdDialogProps) {
  const { t } = useTranslation();
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
      <div
        role="alertdialog"
        aria-modal="true"
        aria-labelledby="below-threshold-title"
        aria-describedby="below-threshold-body"
        className="bg-background flex w-full max-w-md flex-col gap-4 rounded-lg border p-6 text-start shadow-lg"
      >
        <h2 id="below-threshold-title" className="text-lg font-semibold">
          {t("matching.belowThreshold.title")}
        </h2>
        <p id="below-threshold-body">
          {t("matching.belowThreshold.body", {
            name: candidateName,
            band: t(`matching.bands.${band}`),
            score,
          })}
        </p>
        <div className="flex flex-wrap justify-end gap-2">
          <Button variant="outline" disabled={busy} onClick={onCancel}>
            {t("matching.belowThreshold.cancel")}
          </Button>
          <Button disabled={busy} onClick={onConfirm}>
            {t("matching.belowThreshold.confirm")}
          </Button>
        </div>
      </div>
    </div>
  );
}
