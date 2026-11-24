import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import ar from "./ar.json";
import en from "./en.json";
import he from "./he.json";

export const SUPPORTED_LANGUAGES = ["en", "ar", "he"] as const;
export type SupportedLanguage = (typeof SUPPORTED_LANGUAGES)[number];

const RTL_LANGUAGES: ReadonlySet<string> = new Set(["ar", "he"]);

export function isRtl(language: string): boolean {
  return RTL_LANGUAGES.has(language.split("-")[0] ?? language);
}

export function applyDocumentDirection(language: string): void {
  if (typeof document === "undefined") return;
  document.documentElement.lang = language;
  document.documentElement.dir = isRtl(language) ? "rtl" : "ltr";
}

/** Browser storage key of the chosen language (requirement 5.5). */
export const LANGUAGE_STORAGE_KEY = "htb.language";

function isSupported(value: unknown): value is SupportedLanguage {
  return (SUPPORTED_LANGUAGES as readonly unknown[]).includes(value);
}

/** The stored choice when valid, else English (requirement 5.6). */
export function readStoredLanguage(): SupportedLanguage {
  try {
    const stored = window.localStorage.getItem(LANGUAGE_STORAGE_KEY);
    return isSupported(stored) ? stored : "en";
  } catch {
    return "en";
  }
}

function storeLanguage(language: string): void {
  if (!isSupported(language)) return;
  try {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, language);
  } catch {
    // Storage unavailable: the choice lasts for this page only.
  }
}

void i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    ar: { translation: ar },
    he: { translation: he },
  },
  // Read synchronously before the first render (requirement 5.5).
  lng: readStoredLanguage(),
  fallbackLng: "en",
  // An empty or missing value shows the English text, never the key (10.12).
  returnNull: false,
  returnEmptyString: false,
  supportedLngs: SUPPORTED_LANGUAGES,
  interpolation: {
    // React already escapes rendered values.
    escapeValue: false,
  },
});

i18n.on("languageChanged", (language: string) => {
  applyDocumentDirection(language);
  storeLanguage(language);
});
applyDocumentDirection(i18n.language);

export default i18n;
