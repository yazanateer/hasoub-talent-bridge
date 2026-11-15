import { useTranslation } from "react-i18next";

import type { ReferralCount } from "@/lib/jobs/jobsApi";

/** A number when available, else a localized "not available yet" (13.6). No candidate data. */
export function ReferralCountSlot({ count }: { count: ReferralCount }) {
  const { t, i18n } = useTranslation();
  return (
    <p className="text-sm" data-testid="referral-count">
      <span className="font-medium">{t("jobs.referralCount.label")}:</span>{" "}
      {count.available && count.count !== null ? (
        <span>{new Intl.NumberFormat(i18n.language).format(count.count)}</span>
      ) : (
        <span className="text-muted-foreground">
          {t("jobs.referralCount.unavailable")}
        </span>
      )}
    </p>
  );
}
