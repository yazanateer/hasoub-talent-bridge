import { useTranslation } from "react-i18next";

export const MAIN_CONTENT_ID = "main-content";

/** First focusable element; moves focus to the content area (5.13). */
export function SkipLink() {
  const { t } = useTranslation();
  return (
    <a
      href={`#${MAIN_CONTENT_ID}`}
      onClick={(event) => {
        event.preventDefault();
        document.getElementById(MAIN_CONTENT_ID)?.focus();
      }}
      className="bg-primary text-primary-foreground sr-only z-50 rounded-md px-4 py-2 text-sm font-medium focus:not-sr-only focus:fixed focus:start-4 focus:top-2"
    >
      {t("shell.skipToContent")}
    </a>
  );
}
