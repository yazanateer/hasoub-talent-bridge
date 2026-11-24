import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";

import { JobForm } from "@/components/jobs/JobForm";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { ReferrerGate } from "@/components/referrers/ReferrerGate";
import { jobErrorKey } from "@/lib/jobs/errors";
import { REFERRER_JOBS_PATH } from "@/lib/jobs/paths";
import {
  useCreateReferrerJob,
  useReferrerJob,
  useUpdateReferrerJob,
} from "@/lib/jobs/useReferrerJobs";
import { ReferrerThreadsSection } from "@/components/threads/ReferrerThreadsSection";
import { referrerThreadPath } from "@/lib/threads/paths";

const FORM_CARD = "bg-card rounded-lg border p-4 wide:p-6";

function CreateReferrerJob() {
  const { t } = useTranslation();
  const crumbs = useRouteBreadcrumbs();
  const navigate = useNavigate();
  const create = useCreateReferrerJob();
  return (
    <Page width="form">
      <PageHeader breadcrumbs={crumbs} title={t("jobs.admin.createTitle")} />
      <div className={FORM_CARD}>
        <JobForm
          submitLabel={t("jobs.actions.create")}
          onSubmit={async (body) => {
            await create.mutateAsync(body);
            void navigate(REFERRER_JOBS_PATH);
          }}
        />
      </div>
    </Page>
  );
}

function EditReferrerJob({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const crumbs = useRouteBreadcrumbs();
  const navigate = useNavigate();
  const job = useReferrerJob(jobId);
  const update = useUpdateReferrerJob(jobId);

  if (job.isPending) {
    return (
      <Page width="form">
        <LoadingState />
      </Page>
    );
  }
  if (job.isError) {
    return (
      <Page width="form">
        <ErrorState
          message={t(jobErrorKey(job.error))}
          onRetry={() => void job.refetch()}
        />
      </Page>
    );
  }
  return (
    <Page width="form">
      <PageHeader breadcrumbs={crumbs} title={t("jobs.admin.editTitle")} />
      <div className={FORM_CARD}>
        <JobForm
          key={job.data.revision}
          initial={job.data}
          submitLabel={t("jobs.actions.save")}
          onSubmit={async (body) => {
            await update.mutateAsync(body);
            void navigate(REFERRER_JOBS_PATH);
          }}
        />
      </div>
      <div className={FORM_CARD}>
        <ReferrerThreadsSection
          title={t("threads.referrer.jobSectionTitle")}
          anchor={{ kind: "ownJob", jobId }}
          threadPath={referrerThreadPath}
          canStart
        />
      </div>
    </Page>
  );
}

/** Create (``/referrer/jobs/new``) or edit (``/referrer/jobs/:jobId/edit``). A 409
 * from the server (for example a closed job) is shown as a form message. */
export function ReferrerJobFormPage() {
  const { jobId } = useParams();
  return (
    <ReferrerGate>
      {jobId ? <EditReferrerJob jobId={jobId} /> : <CreateReferrerJob />}
    </ReferrerGate>
  );
}

export default ReferrerJobFormPage;
