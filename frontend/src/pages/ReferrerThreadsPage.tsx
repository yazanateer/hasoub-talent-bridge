import { useTranslation } from "react-i18next";

import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { LoadingState } from "@/components/patterns/PageStates";
import { ReferrerThreadsSection } from "@/components/threads/ReferrerThreadsSection";
import { referrerThreadPath } from "@/lib/threads/paths";
import { useReferrerApproved } from "@/lib/threads/useReferrerApproved";

const CARD = "bg-card rounded-lg border p-4 wide:p-6";

/**
 * The Referrer's conversations with HL (threads 23.2, 23.5): account Threads, with
 * the start action for an Approved Referrer, and the Threads on their referral
 * jobs, so a Referrer awaiting approval can still read every existing Thread.
 */
export function ReferrerThreadsPage() {
  const { t } = useTranslation();
  const { approved, isPending } = useReferrerApproved();
  if (isPending) {
    return (
      <Page width="form">
        <LoadingState />
      </Page>
    );
  }
  return (
    <Page width="form">
      <PageHeader title={t("threads.referrer.pageTitle")} />
      <div className={CARD}>
        <ReferrerThreadsSection
          title={t("threads.referrer.accountSectionTitle")}
          anchor={{ kind: "own" }}
          threadPath={referrerThreadPath}
          canStart={approved}
          notice={approved ? undefined : t("threads.referrer.notApproved")}
          filter={(thread) =>
            "anchor_type" in thread && thread.anchor_type === "referrer_account"
          }
        />
      </div>
      <div className={CARD}>
        <ReferrerThreadsSection
          title={t("threads.referrer.jobThreadsTitle")}
          anchor={{ kind: "own" }}
          threadPath={referrerThreadPath}
          canStart={false}
          filter={(thread) =>
            "anchor_type" in thread && thread.anchor_type === "referral_job"
          }
        />
      </div>
    </Page>
  );
}

export default ReferrerThreadsPage;
