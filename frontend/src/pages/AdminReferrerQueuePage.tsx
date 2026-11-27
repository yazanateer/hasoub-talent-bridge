import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { formatDateTime } from "@/components/jobs/format";
import { DeclineForm } from "@/components/referrers/DeclineForm";
import { Button } from "@/components/ui/button";
import { referrerErrorKey } from "@/lib/jobs/errors";
import type { ReferrerProfileAdmin } from "@/lib/referrers/referrersApi";
import {
  useApprovalQueue,
  useApproveReferrer,
  useDeclineReferrer,
} from "@/lib/referrers/useApprovalQueue";
import { adminReferrerAccountPath } from "@/lib/threads/paths";
import { Page } from "@/components/layout/Page";
import { ApprovalStateBadge } from "@/components/referrers/ApprovalStateBadge";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";

function QueueItem({ referrer }: { referrer: ReferrerProfileAdmin }) {
  const { t, i18n } = useTranslation();
  const approve = useApproveReferrer();
  const decline = useDeclineReferrer();
  const [declining, setDeclining] = useState(false);
  const failure = approve.error ?? decline.error;

  return (
    <article
      className="bg-card wide:p-6 flex flex-col gap-3 rounded-lg border p-4"
      data-testid="referrer-queue-item"
      data-actions
    >
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="font-semibold">
          <BidiText>{referrer.full_name}</BidiText>
        </h2>
        <ApprovalStateBadge state={referrer.approval_state} />
      </div>
      <Link
        to={adminReferrerAccountPath(referrer.account_id)}
        className="text-brand text-sm font-medium underline-offset-4 hover:underline"
      >
        {t("threads.admin.accountTitle")}
      </Link>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        <dt className="font-medium">{t("referrer.profile.companyName")}</dt>
        <dd>
          <BidiText>{referrer.company_name}</BidiText>
        </dd>
        <dt className="font-medium">{t("referrer.profile.jobTitle")}</dt>
        <dd>
          <BidiText>{referrer.job_title}</BidiText>
        </dd>
        <dt className="font-medium">{t("referrer.queue.contactEmail")}</dt>
        <dd dir="ltr" className="text-start">
          {referrer.email}
        </dd>
        {referrer.profile_url && (
          <>
            <dt className="font-medium">{t("referrer.profile.profileUrl")}</dt>
            <dd dir="ltr" className="text-start break-all">
              <a
                href={referrer.profile_url}
                target="_blank"
                rel="noreferrer noopener"
                className="text-primary underline-offset-4 hover:underline"
              >
                {referrer.profile_url}
              </a>
            </dd>
          </>
        )}
        <dt className="font-medium">{t("referrer.queue.submittedAt")}</dt>
        <dd>{formatDateTime(referrer.created_at, i18n.language)}</dd>
      </dl>
      {failure && (
        <p role="alert" className="text-destructive text-sm">
          {t(referrerErrorKey(failure))}
        </p>
      )}
      {declining ? (
        <DeclineForm
          id={referrer.account_id}
          pending={decline.isPending}
          onCancel={() => setDeclining(false)}
          onSubmit={(message) =>
            decline.mutate({ accountId: referrer.account_id, message })
          }
        />
      ) : (
        <div className="flex gap-2">
          <Button
            disabled={approve.isPending}
            onClick={() => approve.mutate(referrer.account_id)}
          >
            {t("referrer.queue.approve")}
          </Button>
          <Button variant="outline" onClick={() => setDeclining(true)}>
            {t("referrer.queue.decline")}
          </Button>
        </div>
      )}
    </article>
  );
}

/** Referrers awaiting approval, oldest first, with approve and decline (4.1, 18.4). */
export function AdminReferrerQueuePage() {
  const { t } = useTranslation();
  const queue = useApprovalQueue();

  return (
    <Page>
      <PageHeader title={t("referrer.queue.title")} />
      {queue.isPending ? (
        <LoadingState />
      ) : queue.isError ? (
        <ErrorState
          message={t(referrerErrorKey(queue.error))}
          onRetry={() => void queue.refetch()}
        />
      ) : queue.data.length === 0 ? (
        <EmptyState title={t("referrer.queue.empty")} />
      ) : (
        <ul className="flex flex-col gap-3">
          {queue.data.map((referrer) => (
            <li key={referrer.account_id}>
              <QueueItem referrer={referrer} />
            </li>
          ))}
        </ul>
      )}
    </Page>
  );
}

export default AdminReferrerQueuePage;
