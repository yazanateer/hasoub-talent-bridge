import { useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { SUPPORTED_LANGUAGES, type SupportedLanguage } from "@/i18n";
import { getHealth } from "@/lib/api";

export function HomePage() {
  const { t, i18n } = useTranslation();

  const health = useQuery({
    queryKey: ["health"],
    queryFn: getHealth,
  });

  const backendStatus = health.isPending
    ? t("backend.checking")
    : health.isSuccess && health.data.status === "ok"
      ? t("backend.ok")
      : t("backend.unreachable");

  const currentLanguage = i18n.resolvedLanguage ?? i18n.language;

  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-6 p-6">
      <header className="flex flex-col gap-2">
        <h1 className="text-3xl font-semibold tracking-tight">
          {t("app.title")}
        </h1>
        <p className="text-muted-foreground">{t("app.tagline")}</p>
      </header>

      <section aria-label={t("language.label")} className="flex gap-2">
        {SUPPORTED_LANGUAGES.map((lng: SupportedLanguage) => (
          <Button
            key={lng}
            variant={currentLanguage === lng ? "default" : "outline"}
            aria-pressed={currentLanguage === lng}
            onClick={() => void i18n.changeLanguage(lng)}
          >
            {t(`language.${lng}`)}
          </Button>
        ))}
      </section>

      <p data-testid="backend-status">
        {t("backend.label")}: {backendStatus}
      </p>
    </main>
  );
}

export default HomePage;
