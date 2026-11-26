import { useTranslation } from "react-i18next";

/** The "or" between the Google button and the email form (google-sign-in 1.5). */
export function OrDivider() {
  const { t } = useTranslation();
  return (
    <div className="text-muted-foreground flex items-center gap-3 text-sm">
      <span aria-hidden="true" className="bg-border h-px flex-1" />
      <span>{t("auth.google.or")}</span>
      <span aria-hidden="true" className="bg-border h-px flex-1" />
    </div>
  );
}
