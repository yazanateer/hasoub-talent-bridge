import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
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
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  if (profile.isError) {
    return (
      <p role="alert" className="text-destructive p-6">
        {t("referrer.errors.generic")}
      </p>
    );
  }
  const current = profile.data;
  if (current?.approval_state === "Approved") return <>{children}</>;

  return (
    <main className="mx-auto flex min-h-screen max-w-lg flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold">{t("jobs.referrer.title")}</h1>
      <section
        className="flex flex-col gap-2 rounded-lg border p-4"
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
          className="text-primary underline-offset-4 hover:underline"
        >
          {t("referrer.profile.title")}
        </Link>
      </section>
    </main>
  );
}
