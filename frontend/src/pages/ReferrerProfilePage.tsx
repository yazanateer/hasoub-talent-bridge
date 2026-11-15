import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { ApprovalStateBadge } from "@/components/referrers/ApprovalStateBadge";
import { ReferrerProfileForm } from "@/components/referrers/ReferrerProfileForm";
import { REFERRER_JOBS_PATH } from "@/lib/jobs/paths";
import type { ApprovalState } from "@/lib/referrers/referrersApi";
import {
  useReferrerProfile,
  useSubmitReferrerProfile,
  useUpdateReferrerProfile,
} from "@/lib/referrers/useReferrerProfile";

const STATE_BODY: Record<ApprovalState, string> = {
  Pending_Approval: "referrer.profile.pendingBody",
  Approved: "referrer.profile.approvedBody",
  Declined: "referrer.profile.declinedBody",
};

/** The profile form when none exists (404), else the approval state (18.1). */
export function ReferrerProfilePage() {
  const { t } = useTranslation();
  const profile = useReferrerProfile();
  const submit = useSubmitReferrerProfile();
  const update = useUpdateReferrerProfile();
  const [saved, setSaved] = useState(false);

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

  return (
    <main className="mx-auto flex min-h-screen max-w-lg flex-col gap-6 p-6">
      <h1 className="text-2xl font-semibold">{t("referrer.profile.title")}</h1>
      {current === null ? (
        <ReferrerProfileForm
          submitLabel={t("referrer.profile.submit")}
          onSubmit={(body) => submit.mutateAsync(body)}
        />
      ) : (
        <>
          <section className="flex flex-col gap-2">
            <ApprovalStateBadge state={current.approval_state} />
            <p>{t(STATE_BODY[current.approval_state])}</p>
            {current.approval_state === "Declined" &&
              current.decline_message && (
                <div className="flex flex-col gap-1 rounded-lg border p-4">
                  <h2 className="font-semibold">
                    {t("referrer.profile.declineMessageLabel")}
                  </h2>
                  <BidiText block className="whitespace-pre-line">
                    {current.decline_message}
                  </BidiText>
                </div>
              )}
            {current.approval_state === "Approved" && (
              <Link
                to={REFERRER_JOBS_PATH}
                className="text-primary underline-offset-4 hover:underline"
              >
                {t("jobs.referrer.title")}
              </Link>
            )}
          </section>
          {current.approval_state === "Pending_Approval" ? (
            <>
              <p className="text-muted-foreground text-sm">
                {t("referrer.profile.editNote")}
              </p>
              {saved && (
                <p role="status" className="text-sm">
                  {t("referrer.profile.saved")}
                </p>
              )}
              <ReferrerProfileForm
                key={current.updated_at}
                initial={current}
                submitLabel={t("jobs.actions.save")}
                onSubmit={async (body) => {
                  setSaved(false);
                  await update.mutateAsync(body);
                  setSaved(true);
                }}
              />
            </>
          ) : (
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
              <dt className="font-medium">{t("referrer.profile.fullName")}</dt>
              <dd>
                <BidiText>{current.full_name}</BidiText>
              </dd>
              <dt className="font-medium">
                {t("referrer.profile.companyName")}
              </dt>
              <dd>
                <BidiText>{current.company_name}</BidiText>
              </dd>
              <dt className="font-medium">{t("referrer.profile.jobTitle")}</dt>
              <dd>
                <BidiText>{current.job_title}</BidiText>
              </dd>
              {current.profile_url && (
                <>
                  <dt className="font-medium">
                    {t("referrer.profile.profileUrl")}
                  </dt>
                  <dd dir="ltr" className="text-start break-all">
                    {current.profile_url}
                  </dd>
                </>
              )}
            </dl>
          )}
        </>
      )}
    </main>
  );
}

export default ReferrerProfilePage;
