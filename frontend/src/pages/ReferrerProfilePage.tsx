import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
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

const CARD = "bg-card flex flex-col gap-3 rounded-lg border p-4 wide:p-6";

/** The profile form when none exists (404), else the approval state (18.1). */
export function ReferrerProfilePage() {
  const { t } = useTranslation();
  const profile = useReferrerProfile();
  const submit = useSubmitReferrerProfile();
  const update = useUpdateReferrerProfile();
  const [saved, setSaved] = useState(false);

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

  return (
    <Page width="form">
      <PageHeader title={t("referrer.profile.title")} />
      {current === null ? (
        <div className={CARD}>
          <ReferrerProfileForm
            submitLabel={t("referrer.profile.submit")}
            onSubmit={(body) => submit.mutateAsync(body)}
          />
        </div>
      ) : (
        <>
          <section data-actions className={`${CARD} items-start`}>
            <ApprovalStateBadge state={current.approval_state} />
            <p>{t(STATE_BODY[current.approval_state])}</p>
            {current.approval_state === "Declined" &&
              current.decline_message && (
                <div className="bg-muted flex flex-col gap-1 self-stretch rounded-lg border p-4">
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
                className="text-brand font-medium underline-offset-4 hover:underline"
              >
                {t("jobs.referrer.title")}
              </Link>
            )}
          </section>
          {current.approval_state === "Pending_Approval" ? (
            <div className={CARD}>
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
            </div>
          ) : (
            <dl
              className={`${CARD} wide:grid-cols-[minmax(10rem,auto)_1fr] grid gap-x-6 gap-y-3 text-sm`}
            >
              <dt className="text-muted-foreground">
                {t("referrer.profile.fullName")}
              </dt>
              <dd>
                <BidiText>{current.full_name}</BidiText>
              </dd>
              <dt className="text-muted-foreground">
                {t("referrer.profile.companyName")}
              </dt>
              <dd>
                <BidiText>{current.company_name}</BidiText>
              </dd>
              <dt className="text-muted-foreground">
                {t("referrer.profile.jobTitle")}
              </dt>
              <dd>
                <BidiText>{current.job_title}</BidiText>
              </dd>
              {current.profile_url && (
                <>
                  <dt className="text-muted-foreground">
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
    </Page>
  );
}

export default ReferrerProfilePage;
