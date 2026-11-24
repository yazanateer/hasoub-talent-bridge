import { Check } from "lucide-react";
import { useTranslation } from "react-i18next";

import { SUPPORTED_LANGUAGES } from "@/i18n";

/**
 * Exactly three choices. The current one is marked by a check icon, weight
 * and `aria-pressed`, not by colour alone (requirement 5.3).
 */
export function LanguageSwitcher() {
  const { t, i18n } = useTranslation();
  const current = i18n.resolvedLanguage ?? i18n.language;
  return (
    <div
      role="group"
      aria-label={t("language.label")}
      className="flex items-center gap-1"
    >
      {SUPPORTED_LANGUAGES.map((language) => {
        const selected = current === language;
        return (
          <button
            key={language}
            type="button"
            lang={language}
            aria-pressed={selected}
            onClick={() => void i18n.changeLanguage(language)}
            className={`focus-visible:ring-ring inline-flex h-8 items-center gap-1 rounded-md px-2 text-sm outline-none focus-visible:ring-3 ${
              selected
                ? "bg-muted text-foreground font-semibold"
                : "text-muted-foreground hover:bg-muted hover:text-foreground"
            }`}
          >
            {selected && <Check aria-hidden="true" className="size-3.5" />}
            {t(`language.${language}`)}
          </button>
        );
      })}
    </div>
  );
}
