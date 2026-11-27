import type { ReactNode } from "react";

import { Breadcrumbs } from "@/components/layout/Breadcrumbs";
import type { Crumb } from "@/components/layout/useRouteBreadcrumbs";
import { useDocumentTitle } from "@/components/layout/documentTitleContext";

interface PageHeaderProps {
  title: ReactNode;
  description?: ReactNode;
  breadcrumbs?: readonly Crumb[];
  /** Primary actions; placed at the end of the title row in both directions. */
  actions?: ReactNode;
  /** Meta line under the title (status badges, identifiers). */
  meta?: ReactNode;
  /** Tab title when it differs from the route's default (dynamic names). */
  documentTitle?: string;
  titleTestId?: string;
}

/**
 * The title area of a signed-in page and its only level-one heading
 * (requirements 9.1, 10.7).
 */
export function PageHeader({
  title,
  description,
  breadcrumbs,
  actions,
  meta,
  documentTitle,
  titleTestId,
}: PageHeaderProps) {
  useDocumentTitle(documentTitle);
  return (
    <div className="flex flex-col gap-3">
      {breadcrumbs && <Breadcrumbs items={breadcrumbs} />}
      <div className="flex flex-wrap items-start gap-4">
        <div className="flex min-w-0 flex-col gap-1.5">
          <h1
            data-testid={titleTestId}
            className="wide:text-3xl text-2xl font-semibold tracking-tight"
          >
            {title}
          </h1>
          {description && (
            <div className="text-muted-foreground max-w-prose text-base">
              {description}
            </div>
          )}
          {meta && (
            <div
              data-actions
              className="text-muted-foreground flex flex-wrap items-center gap-x-4 gap-y-1 text-sm"
            >
              {meta}
            </div>
          )}
        </div>
        {actions && (
          <div
            data-actions
            className="ms-auto flex flex-wrap items-center gap-2"
          >
            {actions}
          </div>
        )}
      </div>
    </div>
  );
}
