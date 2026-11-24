import { useTranslation } from "react-i18next";
import { useParams } from "react-router";

import { ReferrerThreadsSection } from "@/components/threads/ReferrerThreadsSection";
import { adminReferrerThreadPath } from "@/lib/threads/paths";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";

/** HL's view of one Referrer Account: its account-attached Threads (threads 22.3). */
export function AdminReferrerAccountPage() {
  const { t } = useTranslation();
  const { accountId = "" } = useParams();
  const crumbs = useRouteBreadcrumbs();
  return (
    <Page width="form">
      <PageHeader
        breadcrumbs={crumbs}
        title={t("threads.admin.accountTitle")}
        meta={
          <span dir="ltr" className="font-mono text-xs break-all">
            {accountId}
          </span>
        }
      />
      <div className="bg-card wide:p-6 rounded-lg border p-4">
        <ReferrerThreadsSection
          title={t("threads.admin.referrerPanelTitle")}
          anchor={{ kind: "adminAccount", accountId }}
          threadPath={adminReferrerThreadPath}
          canStart
        />
      </div>
    </Page>
  );
}

export default AdminReferrerAccountPage;
