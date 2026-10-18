import { useTranslation } from "react-i18next";
import { Link } from "react-router";

export function NotAuthorizedPage() {
  const { t } = useTranslation();
  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-4 p-6 text-start">
      <h1 className="text-2xl font-semibold">{t("notAuthorized.title")}</h1>
      <p className="text-muted-foreground">{t("notAuthorized.body")}</p>
      <Link to="/" className="text-primary underline-offset-4 hover:underline">
        {t("notAuthorized.home")}
      </Link>
    </main>
  );
}

export default NotAuthorizedPage;
