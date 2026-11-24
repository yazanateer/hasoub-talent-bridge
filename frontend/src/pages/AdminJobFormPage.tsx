import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";

import { JobForm } from "@/components/jobs/JobForm";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { jobErrorKey } from "@/lib/jobs/errors";
import { adminJobPath } from "@/lib/jobs/paths";
import {
  useAdminJob,
  useCreateAdminJob,
  useUpdateAdminJob,
} from "@/lib/jobs/useAdminJobs";

const FORM_CARD = "bg-card rounded-lg border p-4 wide:p-6";

function CreateAdminJob() {
  const { t } = useTranslation();
  const crumbs = useRouteBreadcrumbs();
  const navigate = useNavigate();
  const create = useCreateAdminJob();
  return (
    <Page width="form">
      <PageHeader breadcrumbs={crumbs} title={t("jobs.admin.createTitle")} />
      <div className={FORM_CARD}>
        <JobForm
          submitLabel={t("jobs.actions.create")}
          onSubmit={async (body) => {
            const job = await create.mutateAsync(body);
            void navigate(adminJobPath(job.id));
          }}
        />
      </div>
    </Page>
  );
}

function EditAdminJob({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const crumbs = useRouteBreadcrumbs();
  const navigate = useNavigate();
  const job = useAdminJob(jobId);
  const update = useUpdateAdminJob(jobId);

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
            void navigate(adminJobPath(jobId));
          }}
        />
      </div>
    </Page>
  );
}

/** HL-posted job create (``/admin/jobs/new``) or any job's edit (``/admin/jobs/:jobId/edit``). */
export function AdminJobFormPage() {
  const { jobId } = useParams();
  return jobId ? <EditAdminJob jobId={jobId} /> : <CreateAdminJob />;
}

export default AdminJobFormPage;
