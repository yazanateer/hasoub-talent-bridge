import { useTranslation } from "react-i18next";

import { ReferrerThreadsSection } from "@/components/threads/ReferrerThreadsSection";
import { referrerThreadPath } from "@/lib/threads/paths";
import { useReferrerApproved } from "@/lib/threads/useReferrerApproved";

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
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-6 p-4 sm:p-6">
      <h1 className="text-2xl font-semibold">
        {t("threads.referrer.pageTitle")}
      </h1>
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
      <ReferrerThreadsSection
        title={t("threads.referrer.jobThreadsTitle")}
        anchor={{ kind: "own" }}
        threadPath={referrerThreadPath}
        canStart={false}
        filter={(thread) =>
          "anchor_type" in thread && thread.anchor_type === "referral_job"
        }
      />
    </main>
  );
}

export default ReferrerThreadsPage;
