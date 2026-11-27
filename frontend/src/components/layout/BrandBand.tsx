import { useTranslation } from "react-i18next";

/**
 * The flat brand band on each Role's home page (brand-theme 5.1-5.3, 5.6-5.8):
 * the product name in the display face and the tagline, on the brand colour.
 * Plain paragraphs, not a heading or a landmark: `PageHeader` keeps the page's
 * one level-one heading (5.5). No image, gradient or animation (5.2).
 */
export function BrandBand() {
  const { t } = useTranslation();
  return (
    <div
      data-testid="brand-band"
      className="bg-brand text-brand-foreground px-4 py-6 text-center"
    >
      <p className="font-heading text-2xl font-semibold text-balance">
        {t("app.title")}
      </p>
      <p className="mt-1 text-pretty">{t("app.tagline")}</p>
    </div>
  );
}
