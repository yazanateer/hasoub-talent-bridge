import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";

import { JobForm } from "@/components/jobs/JobForm";
import { jobErrorKey } from "@/lib/jobs/errors";
import { adminJobPath } from "@/lib/jobs/paths";
import {
  useAdminJob,
  useCreateAdminJob,
  useUpdateAdminJob,
} from "@/lib/jobs/useAdminJobs";

function CreateAdminJob() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const create = useCreateAdminJob();
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold">{t("jobs.admin.createTitle")}</h1>
      <JobForm
        submitLabel={t("jobs.actions.create")}
        onSubmit={async (body) => {
          const job = await create.mutateAsync(body);
          void navigate(adminJobPath(job.id));
        }}
      />
    </main>
  );
}

function EditAdminJob({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const job = useAdminJob(jobId);
  const update = useUpdateAdminJob(jobId);

  if (job.isPending) {
    return (
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  if (job.isError) {
    return (
      <p role="alert" className="text-destructive p-6">
        {t(jobErrorKey(job.error))}
      </p>
    );
  }
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold">{t("jobs.admin.editTitle")}</h1>
      <JobForm
        key={job.data.revision}
        initial={job.data}
        submitLabel={t("jobs.actions.save")}
        onSubmit={async (body) => {
          await update.mutateAsync(body);
          void navigate(adminJobPath(jobId));
        }}
      />
    </main>
  );
}

/** HL-posted job create (``/admin/jobs/new``) or any job's edit (``/admin/jobs/:jobId/edit``). */
export function AdminJobFormPage() {
  const { jobId } = useParams();
  return jobId ? <EditAdminJob jobId={jobId} /> : <CreateAdminJob />;
}

export default AdminJobFormPage;
