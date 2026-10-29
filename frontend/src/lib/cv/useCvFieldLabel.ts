import { useTranslation } from "react-i18next";

const KNOWN_FIELDS = new Set(["full_name", "email", "phone", "profile_url"]);

/** Localized label for an extracted CV field name. */
export function useCvFieldLabel(): (name: string) => string {
  const { t } = useTranslation();
  return (name: string) => {
    const skill = /^skill_(\d+)$/.exec(name);
    if (skill) return t("cv.fields.skill", { n: skill[1] });
    // Unknown extractor field names are shown as-is (they are data, not UI copy).
    return KNOWN_FIELDS.has(name) ? t(`cv.fields.${name}`) : name;
  };
}
