import { ExternalLink, Pencil, Trash2 } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { BidiText } from "@/components/BidiText";
import { CourseLinkForm } from "@/components/insights/CourseLinkForm";
import { ConfirmDialog } from "@/components/patterns/ConfirmDialog";
import { Button } from "@/components/ui/button";
import type { CourseLink } from "@/lib/insights/insightsApi";
import type { CourseLinkUpdateValues } from "@/lib/insights/schemas";

interface CourseLinkAdminListProps {
  links: readonly CourseLink[];
  /** Display names of skill tokens; a token without one is shown as written. */
  labels: ReadonlyMap<string, string>;
  onUpdate: (id: string, values: CourseLinkUpdateValues) => Promise<unknown>;
  onRemove: (link: CourseLink) => void;
}

/**
 * Every Course_Link with its skill, editable in place and removable after a
 * confirmation that names it (skill-gap-insights 5.2). Each change is recorded
 * by the server (5.5).
 */
export function CourseLinkAdminList({
  links,
  labels,
  onUpdate,
  onRemove,
}: CourseLinkAdminListProps) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState<string | null>(null);

  if (links.length === 0) {
    return (
      <p className="text-muted-foreground text-sm">
        {t("insights.courseLinks.empty")}
      </p>
    );
  }

  return (
    <ul data-testid="course-link-list" className="flex flex-col border-t">
      {links.map((link) => {
        const skill = labels.get(link.skill) ?? link.skill;
        return (
          <li
            key={link.id}
            data-testid="course-link-row"
            className="flex flex-col gap-3 border-b py-3"
          >
            {editing === link.id ? (
              <CourseLinkForm
                id={`course-link-${link.id}`}
                mode="edit"
                defaultValues={{
                  skill: link.skill,
                  title: link.title,
                  url: link.url,
                }}
                onSubmit={async ({ title, url }) => {
                  await onUpdate(link.id, { title, url });
                  setEditing(null);
                }}
                onCancel={() => setEditing(null)}
              />
            ) : (
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="flex min-w-0 flex-col gap-1">
                  <span className="text-muted-foreground text-xs font-medium">
                    <BidiText>{skill}</BidiText>
                  </span>
                  <a
                    href={link.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="text-brand focus-visible:ring-ring/50 inline-flex items-center gap-1.5 rounded-sm font-medium underline-offset-4 hover:underline focus-visible:ring-3 focus-visible:outline-none"
                  >
                    <BidiText>{link.title}</BidiText>
                    <ExternalLink
                      aria-hidden="true"
                      className="size-3.5 shrink-0 rtl:-scale-x-100"
                    />
                  </a>
                  <span
                    dir="ltr"
                    className="text-muted-foreground text-start text-xs break-all"
                  >
                    {link.url}
                  </span>
                </div>
                <div className="flex flex-wrap gap-2">
                  <Button
                    type="button"
                    variant="outline"
                    aria-label={t("insights.courseLinks.editLabel", {
                      title: link.title,
                    })}
                    onClick={() => setEditing(link.id)}
                  >
                    <Pencil aria-hidden="true" data-icon="inline-start" />
                    {t("insights.courseLinks.edit")}
                  </Button>
                  <ConfirmDialog
                    trigger={
                      <Button
                        type="button"
                        variant="outline"
                        aria-label={t("insights.courseLinks.removeLabel", {
                          title: link.title,
                        })}
                      >
                        <Trash2 aria-hidden="true" data-icon="inline-start" />
                        {t("insights.courseLinks.remove")}
                      </Button>
                    }
                    title={t("insights.courseLinks.removeTitle")}
                    description={t("insights.courseLinks.removeBody", {
                      title: link.title,
                      skill,
                    })}
                    actionLabel={t("insights.courseLinks.remove")}
                    destructive
                    onConfirm={() => onRemove(link)}
                  />
                </div>
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
