import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";

import { JobForm } from "@/components/jobs/JobForm";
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

function CreateReferrerJob() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const create = useCreateReferrerJob();
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-4 p-6">
      <h1 className="text-2xl font-semibold">{t("jobs.admin.createTitle")}</h1>
      <JobForm
        submitLabel={t("jobs.actions.create")}
        onSubmit={async (body) => {
          await create.mutateAsync(body);
          void navigate(REFERRER_JOBS_PATH);
        }}
      />
    </main>
  );
}

function EditReferrerJob({ jobId }: { jobId: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const job = useReferrerJob(jobId);
  const update = useUpdateReferrerJob(jobId);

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
          void navigate(REFERRER_JOBS_PATH);
        }}
      />
      <ReferrerThreadsSection
        title={t("threads.referrer.jobSectionTitle")}
        anchor={{ kind: "ownJob", jobId }}
        threadPath={referrerThreadPath}
        canStart
      />
    </main>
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
