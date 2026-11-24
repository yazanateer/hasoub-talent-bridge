import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { REFERRER_PROFILE_PATH } from "@/lib/referrers/paths";
import { useReferrerProfile } from "@/lib/referrers/useReferrerProfile";

/**
 * Renders ``children`` only for an Approved Referrer. Otherwise it explains why
 * posting is unavailable and renders no posting control, so no job endpoint is
 * called (referrers-and-jobs 18.2). The server enforces the same rule.
 */
export function ReferrerGate({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const profile = useReferrerProfile();

  if (profile.isPending) {
    return (
      <Page width="form">
        <LoadingState />
      </Page>
    );
  }
  if (profile.isError) {
    return (
      <Page width="form">
        <ErrorState
          message={t("referrer.errors.generic")}
          onRetry={() => void profile.refetch()}
        />
      </Page>
    );
  }
  const current = profile.data;
  if (current?.approval_state === "Approved") return <>{children}</>;

  return (
    <Page width="form">
      <PageHeader title={t("jobs.referrer.title")} />
      <section
        className="bg-card wide:p-6 flex flex-col items-start gap-2 rounded-lg border p-4"
        data-testid="posting-unavailable"
      >
        <h2 className="font-semibold">{t("jobs.referrer.notApproved")}</h2>
        {current?.approval_state === "Declined" ? (
          <>
            <p>{t("jobs.referrer.declinedExplain")}</p>
            {current.decline_message && (
              <>
                <h3 className="text-sm font-medium">
                  {t("referrer.profile.declineMessageLabel")}
                </h3>
                <BidiText block className="whitespace-pre-line">
                  {current.decline_message}
                </BidiText>
              </>
            )}
          </>
        ) : (
          <p>{t("jobs.referrer.pendingExplain")}</p>
        )}
        <Link
          to={REFERRER_PROFILE_PATH}
          className="text-brand font-medium underline-offset-4 hover:underline"
        >
          {t("referrer.profile.title")}
        </Link>
      </section>
    </Page>
  );
}
