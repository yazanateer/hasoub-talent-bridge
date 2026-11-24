import { Briefcase } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

/** Product mark and name; generic icon, no third-party logo (9.19). */
export function BrandMark({ to }: { to: string }) {
  const { t } = useTranslation();
  return (
    <Link
      to={to}
      className="focus-visible:ring-ring flex min-w-0 items-center gap-2 rounded-md outline-none focus-visible:ring-3"
    >
      <span className="bg-primary text-primary-foreground flex size-8 shrink-0 items-center justify-center rounded-md">
        <Briefcase aria-hidden="true" className="size-4" />
      </span>
      <span className="truncate text-base font-semibold">{t("app.title")}</span>
    </Link>
  );
}
