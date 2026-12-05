import { cn } from "cn";
import { useTranslation } from "react-i18next";
import { NavLink } from "react-router";

import {
  ADMIN_EXTERNAL_JOBS_PATH,
  ADMIN_EXTERNAL_REVIEW_PATH,
  ADMIN_EXTERNAL_RUNS_PATH,
} from "@/lib/externalJobs/paths";
import { useReviewQueueCount } from "@/lib/externalJobs/useExternalJobs";

const TABS = [
  { to: ADMIN_EXTERNAL_JOBS_PATH, key: "companies", end: true },
  { to: ADMIN_EXTERNAL_REVIEW_PATH, key: "review", end: false },
  { to: ADMIN_EXTERNAL_RUNS_PATH, key: "runs", end: false },
] as const;

/**
 * The External Jobs section's views (List pattern: segmented tabs with
 * counts). Links, not tabs, because each view is its own route; the current
 * one carries `aria-current="page"`.
 */
export function ExternalJobsTabs() {
  const { t } = useTranslation();
  const count = useReviewQueueCount("HL_Admin");
  return (
    <nav
      aria-label={t("externalJobs.tabs.label")}
      className="flex w-fit max-w-full gap-1 overflow-x-auto rounded-lg border p-1"
    >
      {TABS.map((tab) => (
        <NavLink
          key={tab.key}
          to={tab.to}
          end={tab.end}
          className={({ isActive }) =>
            cn(
              "focus-visible:ring-ring/50 inline-flex min-h-11 items-center gap-2 rounded-md px-3 text-sm whitespace-nowrap outline-none focus-visible:ring-3",
              isActive
                ? "bg-muted text-foreground font-medium"
                : "text-muted-foreground hover:bg-muted hover:text-foreground",
            )
          }
        >
          {t(`externalJobs.tabs.${tab.key}`)}
          {tab.key === "review" && count.isSuccess && (
            <span className="text-muted-foreground tabular-nums">
              {count.data}
            </span>
          )}
        </NavLink>
      ))}
    </nav>
  );
}
