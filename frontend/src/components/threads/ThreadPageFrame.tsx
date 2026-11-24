import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { BidiText } from "@/components/BidiText";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  type Crumb,
  useRouteBreadcrumbs,
} from "@/components/layout/useRouteBreadcrumbs";

/**
 * Page frame of a single Thread: the subject is the page's one heading and the
 * breadcrumbs lead back to the list (requirements 8.10, 10.7).
 */
export function ThreadPageFrame({
  subject,
  fallbackTitleKey,
  breadcrumbs,
  children,
}: {
  subject: string | undefined;
  fallbackTitleKey: string;
  /** Ancestors when the route alone cannot build their addresses. */
  breadcrumbs?: readonly Crumb[];
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const routeCrumbs = useRouteBreadcrumbs();
  const crumbs = breadcrumbs ?? routeCrumbs;
  return (
    <Page width="form">
      <PageHeader
        breadcrumbs={crumbs}
        title={subject ? <BidiText>{subject}</BidiText> : t(fallbackTitleKey)}
        documentTitle={subject}
      />
      {children}
    </Page>
  );
}
