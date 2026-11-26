import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

/** The generic mark; replaced by the official Hasoub mark when HL supplies it. */
const MARK_SRC = "/brand-mark.svg";

/**
 * Product mark and name (brand-theme 4.1, 4.4, 4.7). The mark is decorative
 * because the name sits next to it; if the image fails to load it is hidden
 * and the name still shows. No third-party logo (9.19).
 */
export function BrandMark({ to }: { to: string }) {
  const { t } = useTranslation();
  const [markFailed, setMarkFailed] = useState(false);
  return (
    <Link
      to={to}
      className="focus-visible:ring-ring flex min-w-0 items-center gap-2 rounded-md outline-none focus-visible:ring-3"
    >
      {!markFailed && (
        <img
          src={MARK_SRC}
          alt=""
          width={32}
          height={32}
          className="size-8 shrink-0 rounded-md"
          onError={() => setMarkFailed(true)}
        />
      )}
      <span className="font-heading truncate text-base font-semibold">
        {t("app.title")}
      </span>
    </Link>
  );
}
