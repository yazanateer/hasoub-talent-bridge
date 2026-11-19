import { useTranslation } from "react-i18next";
import { Link } from "react-router";

interface ThreadNotFoundProps {
  backTo: string;
}

/** Shown for a missing or inaccessible Thread; says nothing about which (24.12). */
export function ThreadNotFound({ backTo }: ThreadNotFoundProps) {
  const { t } = useTranslation();
  return (
    <section role="alert" className="flex flex-col gap-2">
      <h2 className="text-lg font-semibold">{t("threads.notFound.title")}</h2>
      <p className="text-muted-foreground">{t("threads.notFound.body")}</p>
      <Link
        to={backTo}
        className="text-primary underline-offset-4 hover:underline"
      >
        {t("threads.view.back")}
      </Link>
    </section>
  );
}
