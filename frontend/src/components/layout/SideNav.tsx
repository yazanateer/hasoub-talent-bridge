import { cn } from "cn";
import { useTranslation } from "react-i18next";
import { Link, useLocation } from "react-router";

import { useSession } from "@/lib/auth/useSession";
import type { NavItem } from "@/lib/nav/navConfig";
import { currentNavId } from "@/lib/routes/access";

interface SideNavProps {
  items: readonly NavItem[];
  /** Called after an entry is activated (closes the narrow sheet). */
  onNavigate?: () => void;
  idPrefix: string;
}

/**
 * The Role's navigation entries. Exactly one entry is current, also for child
 * pages (requirements 5.11, 8.7); unavailable entries stay visible and say why
 * (8.5, 8.6).
 */
export function SideNav({ items, onNavigate, idPrefix }: SideNavProps) {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const { session } = useSession();
  const current = currentNavId(pathname, session?.role);
  return (
    <ul className="flex flex-col gap-0.5">
      {items.map((item) => {
        const isCurrent = item.id === current;
        const reasonId = `${idPrefix}-${item.id}-reason`;
        const Icon = item.icon;
        return (
          <li key={item.id}>
            <Link
              to={item.to}
              data-nav-id={item.id}
              aria-current={isCurrent ? "page" : undefined}
              aria-describedby={
                item.unavailableReasonKey ? reasonId : undefined
              }
              onClick={onNavigate}
              className={cn(
                "focus-visible:ring-ring flex min-h-9 items-start gap-2.5 rounded-md px-3 py-2 text-sm outline-none focus-visible:ring-3",
                isCurrent
                  ? "bg-muted text-foreground font-semibold"
                  : "text-muted-foreground hover:bg-muted hover:text-foreground",
              )}
            >
              <Icon aria-hidden="true" className="mt-0.5 size-4 shrink-0" />
              <span className="flex min-w-0 flex-1 flex-col">
                <span>{t(item.labelKey)}</span>
                {item.unavailableReasonKey && (
                  <span
                    id={reasonId}
                    className="text-muted-foreground text-xs font-normal"
                  >
                    {t(item.unavailableReasonKey)}
                  </span>
                )}
              </span>
              {item.badgeText && (
                <span className="bg-brand text-brand-foreground rounded-full px-1.5 text-xs font-semibold tabular-nums">
                  <span aria-hidden="true">{item.badgeText}</span>
                  <span className="sr-only">
                    {t("nav.badgeLabel", { count: item.badgeText })}
                  </span>
                </span>
              )}
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
