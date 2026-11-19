import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { ReferrerThreadsSection } from "@/components/threads/ReferrerThreadsSection";
import { ADMIN_REFERRERS_PATH } from "@/lib/referrers/paths";
import { adminReferrerThreadPath } from "@/lib/threads/paths";

/** HL's view of one Referrer Account: its account-attached Threads (threads 22.3). */
export function AdminReferrerAccountPage() {
  const { t } = useTranslation();
  const { accountId = "" } = useParams();
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 p-4 sm:p-6">
      <Link
        to={ADMIN_REFERRERS_PATH}
        className="text-primary text-sm underline-offset-4 hover:underline"
      >
        {t("threads.view.back")}
      </Link>
      <div className="flex flex-col gap-1">
        <p className="text-muted-foreground text-sm">
          {t("threads.admin.accountTitle")}
        </p>
        <h1 dir="ltr" className="text-start font-mono text-sm break-all">
          {accountId}
        </h1>
      </div>
      <ReferrerThreadsSection
        title={t("threads.admin.referrerPanelTitle")}
        anchor={{ kind: "adminAccount", accountId }}
        threadPath={adminReferrerThreadPath}
        canStart
      />
    </main>
  );
}

export default AdminReferrerAccountPage;
