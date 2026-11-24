import { ChevronRight } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import type { Crumb } from "@/components/layout/useRouteBreadcrumbs";

/**
 * Breadcrumb trail; every ancestor links to its page and the separator
 * chevron mirrors in right-to-left languages (requirements 8.10, 10.8).
 */
export function Breadcrumbs({ items }: { items: readonly Crumb[] }) {
  const { t } = useTranslation();
  if (items.length === 0) return null;
  return (
    <nav aria-label={t("shell.breadcrumbs")}>
      <ol className="text-muted-foreground flex flex-wrap items-center gap-1.5 text-sm">
        {/* Every crumb is an ancestor; a separator leads to the page title. */}
        {items.map((item, index) => {
          return (
            <li key={index} className="inline-flex items-center gap-1.5">
              {item.to ? (
                <Link
                  to={item.to}
                  className="hover:text-foreground underline-offset-4 hover:underline"
                >
                  {item.label}
                </Link>
              ) : (
                <span>{item.label}</span>
              )}
              <ChevronRight
                aria-hidden="true"
                className="size-3.5 rtl:rotate-180"
              />
            </li>
          );
        })}
      </ol>
    </nav>
  );
}
