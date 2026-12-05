import { useTranslation } from "react-i18next";

/** The placeholder shown in place of a field a peer service could not supply (12.14). */
export function DetailsUnavailable() {
  const { t } = useTranslation();
  return (
    <span
      data-testid="details-unavailable"
      className="text-muted-foreground text-sm italic"
    >
      {t("referrals.detailsUnavailable")}
    </span>
  );
}
