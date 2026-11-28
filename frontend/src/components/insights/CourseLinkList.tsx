import { ExternalLink } from "lucide-react";
import { useTranslation } from "react-i18next";

import { BidiText } from "@/components/BidiText";
import type { CourseLink } from "@/lib/insights/insightsApi";

/**
 * The HasoubLabs courses attached to one skill (skill-gap-insights 5.1). With
 * none, nothing is shown and nothing is suggested in their place (5.4).
 */
export function CourseLinkList({ links }: { links: readonly CourseLink[] }) {
  const { t } = useTranslation();
  if (links.length === 0) return null;
  return (
    <div data-testid="course-links" className="flex flex-col gap-1.5">
      <h4 className="text-sm font-medium">{t("insights.candidate.courses")}</h4>
      <ul className="flex flex-col gap-1">
        {links.map((link) => (
          <li key={link.id}>
            <a
              href={link.url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-brand focus-visible:ring-ring/50 inline-flex items-center gap-1.5 rounded-sm text-sm font-medium underline-offset-4 hover:underline focus-visible:ring-3 focus-visible:outline-none"
            >
              <BidiText>{link.title}</BidiText>
              <ExternalLink
                aria-hidden="true"
                className="size-3.5 shrink-0 rtl:-scale-x-100"
              />
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
