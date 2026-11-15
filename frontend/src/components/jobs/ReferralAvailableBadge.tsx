import { useTranslation } from "react-i18next";

/** The only Referrer-related fact a Candidate sees about a referral job (A9). */
export function ReferralAvailableBadge() {
  const { t } = useTranslation();
  return (
    <span
      data-testid="referral-available"
      className="bg-primary/10 text-primary inline-flex w-fit rounded-md px-2 py-0.5 text-xs font-medium"
    >
      {t("jobs.referralAvailable")}
    </span>
  );
}
