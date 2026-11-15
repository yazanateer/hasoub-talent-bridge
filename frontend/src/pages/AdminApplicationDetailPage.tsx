import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import {
  CandidateCell,
  JobCell,
} from "@/components/applications/AdminApplicationCells";
import { ApplicationStatusBadge } from "@/components/applications/ApplicationStatusBadge";
import { ApplicationTimelineList } from "@/components/applications/ApplicationTimelineList";
import { OverrideControl } from "@/components/applications/OverrideControl";
import { formatDateTime } from "@/components/jobs/format";
import { applicationErrorKey } from "@/lib/applications/errors";
import { ADMIN_APPLICATIONS_PATH } from "@/lib/applications/paths";
import { useAdminApplication } from "@/lib/applications/useAdminApplications";

/** One application for an HL_Admin: its fields, job, candidate and timeline. */
export function AdminApplicationDetailPage() {
  const { t, i18n } = useTranslation();
  const { applicationId } = useParams();
  const application = useAdminApplication(applicationId);

  const back = (
    <Link
      to={ADMIN_APPLICATIONS_PATH}
      className="text-primary underline-offset-4 hover:underline"
    >
      {t("applications.admin.back")}
    </Link>
  );

  if (application.isPending) {
    return (
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  if (application.isError) {
    return (
      <main className="mx-auto flex max-w-3xl flex-col gap-4 p-6">
        <p role="alert" className="text-destructive">
          {t(applicationErrorKey(application.error))}
        </p>
        {back}
      </main>
    );
  }
  const current = application.data;

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-4 p-6">
      {back}
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="text-2xl font-semibold">
          {t("applications.admin.detailTitle")}
        </h1>
        <ApplicationStatusBadge status={current.status} />
        {current.needs_attention && (
          <span
            data-testid="needs-attention"
            className="rounded-md border px-1.5 py-0.5 text-xs font-medium"
          >
            {t("applications.admin.needsAttention")}
          </span>
        )}
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2 text-sm">
        <dt className="font-medium">{t("applications.list.candidate")}</dt>
        <dd>
          <CandidateCell item={current} />
        </dd>
        <dt className="font-medium">
          {t("applications.admin.candidateAccount")}
        </dt>
        <dd dir="ltr" className="text-start font-mono text-xs">
          {current.candidate_account_id}
        </dd>
        <dt className="font-medium">{t("applications.list.job")}</dt>
        <dd>
          <JobCell item={current} />
        </dd>
        <dt className="font-medium">{t("applications.admin.createdAt")}</dt>
        <dd>{formatDateTime(current.created_at, i18n.language)}</dd>
        <dt className="font-medium">{t("applications.list.lastChange")}</dt>
        <dd>{formatDateTime(current.status_changed_at, i18n.language)}</dd>
        {current.submission_marker_at && (
          <>
            <dt className="font-medium">
              {t("applications.admin.submittedAt")}
            </dt>
            <dd>
              {formatDateTime(current.submission_marker_at, i18n.language)}
            </dd>
          </>
        )}
        {current.placement_status && (
          <>
            <dt className="font-medium">{t("applications.admin.placement")}</dt>
            <dd data-testid="placement-status">
              {t(
                `applications.admin.placementStatus.${current.placement_status}`,
              )}
            </dd>
          </>
        )}
      </dl>
      <OverrideControl
        applicationId={current.id}
        currentStatus={current.status}
      />
      <ApplicationTimelineList entries={current.timeline} />
    </main>
  );
}

export default AdminApplicationDetailPage;
