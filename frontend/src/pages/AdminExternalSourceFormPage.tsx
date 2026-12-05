import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { useNavigate, useParams } from "react-router";

import { BidiText } from "@/components/BidiText";
import { SourceApprovalDialog } from "@/components/externalJobs/SourceApprovalDialog";
import { SourceStatusBadge } from "@/components/externalJobs/SourceStatusBadge";
import { inputClass } from "@/components/externalJobs/styles";
import { formatDateTime } from "@/components/jobs/format";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import {
  FormError,
  FormField,
  SubmitButton,
} from "@/components/patterns/FormField";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { useToast } from "@/components/patterns/toastContext";
import { externalJobErrorKey } from "@/lib/externalJobs/errors";
import {
  type ExternalCompany,
  type ExternalSource,
  PROVIDERS,
} from "@/lib/externalJobs/externalJobsApi";
import { adminExternalCompanyPath } from "@/lib/externalJobs/paths";
import {
  type CompanyForm,
  companySchema,
  type SourceForm,
  sourceSchema,
} from "@/lib/externalJobs/schemas";
import {
  useApproveSource,
  useCreateCompany,
  useCreateSource,
  useExternalCompany,
  useUpdateCompany,
} from "@/lib/externalJobs/useExternalJobs";

/** Create or rename an External_Company; the input is kept on failure (23.2, 23.8). */
function CompanyNameForm({
  initial,
  submitLabel,
  onSubmit,
}: {
  initial: string;
  submitLabel: string;
  onSubmit: (displayName: string) => Promise<unknown>;
}) {
  const { t } = useTranslation();
  const {
    register,
    handleSubmit,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<CompanyForm>({
    resolver: zodResolver(companySchema),
    defaultValues: { display_name: initial },
  });
  const submit = handleSubmit(async ({ display_name }) => {
    try {
      await onSubmit(display_name);
    } catch (error) {
      setError("root", { message: externalJobErrorKey(error) });
    }
  });
  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-4">
      <FormField
        id="company-display_name"
        label={t("externalJobs.companies.name")}
        error={errors.display_name?.message && t(errors.display_name.message)}
        required
      >
        {(control) => (
          <input
            {...control}
            dir="auto"
            className={inputClass}
            {...register("display_name")}
          />
        )}
      </FormField>
      <FormError
        testId="company-form-error"
        message={errors.root?.message && t(errors.root.message)}
      />
      <SubmitButton
        pending={isSubmitting}
        pendingLabel={t("externalJobs.form.saving")}
        className="min-h-11 w-fit"
      >
        {submitLabel}
      </SubmitButton>
    </form>
  );
}

/** Add a Source with its Provider chosen from the Provider_Allowlist (23.2). */
function AddSourceForm({ companyId }: { companyId: string }) {
  const { t } = useTranslation();
  const toast = useToast();
  const create = useCreateSource(companyId);
  const {
    register,
    handleSubmit,
    setError,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<SourceForm>({
    resolver: zodResolver(sourceSchema),
    defaultValues: { provider: "greenhouse", source_identifier: "" },
  });
  const submit = handleSubmit(async (body) => {
    try {
      await create.mutateAsync(body);
      reset({ provider: body.provider, source_identifier: "" });
      toast({ message: t("externalJobs.sources.added") });
    } catch (error) {
      setError("root", { message: externalJobErrorKey(error) });
    }
  });
  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-4">
      <div className="grid gap-4 md:grid-cols-2">
        <FormField
          id="source-provider"
          label={t("externalJobs.sources.provider")}
          error={errors.provider?.message && t(errors.provider.message)}
          required
        >
          {(control) => (
            <select
              {...control}
              className={inputClass}
              {...register("provider")}
            >
              {PROVIDERS.map((provider) => (
                <option key={provider} value={provider}>
                  {t(`externalJobs.provider.${provider}`)}
                </option>
              ))}
            </select>
          )}
        </FormField>
        <FormField
          id="source-source_identifier"
          label={t("externalJobs.sources.identifier")}
          helper={t("externalJobs.sources.identifierHelp")}
          error={
            errors.source_identifier?.message &&
            t(errors.source_identifier.message)
          }
          required
        >
          {(control) => (
            <input
              {...control}
              dir="ltr"
              className={inputClass}
              {...register("source_identifier")}
            />
          )}
        </FormField>
      </div>
      <FormError
        testId="source-form-error"
        message={errors.root?.message && t(errors.root.message)}
      />
      <SubmitButton
        pending={isSubmitting}
        pendingLabel={t("externalJobs.form.saving")}
        className="min-h-11 w-fit"
      >
        {t("externalJobs.sources.add")}
      </SubmitButton>
    </form>
  );
}

function SourceCard({
  company,
  source,
}: {
  company: ExternalCompany;
  source: ExternalSource;
}) {
  const { t, i18n } = useTranslation();
  const toast = useToast();
  const approve = useApproveSource();
  const approval = source.latest_approval;
  return (
    <li
      data-testid="source-card"
      className="flex flex-col gap-3 rounded-lg border p-4"
    >
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-medium">
          {t(`externalJobs.provider.${source.provider}`)}
        </span>
        <span dir="ltr" className="text-muted-foreground text-sm break-all">
          {source.source_identifier}
        </span>
        <SourceStatusBadge source={source} />
      </div>
      {approval ? (
        <p className="text-muted-foreground text-sm">
          {t("externalJobs.sources.approvedAt", {
            date: formatDateTime(approval.approved_at, i18n.language),
          })}{" "}
          <BidiText>{approval.note}</BidiText>
        </p>
      ) : (
        <p className="text-muted-foreground text-sm">
          {t("externalJobs.sources.notApproved")}
        </p>
      )}
      {!source.enabled && (
        <div>
          <SourceApprovalDialog
            source={source}
            pending={approve.isPending}
            onApprove={async (note) => {
              await approve.mutateAsync({
                companyId: company.id,
                sourceId: source.id,
                note,
              });
              toast({ message: t("externalJobs.sources.approved") });
            }}
          />
        </div>
      )}
    </li>
  );
}

function CreateCompany() {
  const { t } = useTranslation();
  const crumbs = useRouteBreadcrumbs();
  const navigate = useNavigate();
  const create = useCreateCompany();
  return (
    <Page width="form">
      <PageHeader
        breadcrumbs={crumbs}
        title={t("externalJobs.companies.createTitle")}
      />
      <Panel title={t("externalJobs.companies.detailsTitle")}>
        <CompanyNameForm
          initial=""
          submitLabel={t("externalJobs.companies.create")}
          onSubmit={async (name) => {
            const company = await create.mutateAsync(name);
            void navigate(adminExternalCompanyPath(company.id));
          }}
        />
      </Panel>
    </Page>
  );
}

function EditCompany({ companyId }: { companyId: string }) {
  const { t } = useTranslation();
  const crumbs = useRouteBreadcrumbs();
  const toast = useToast();
  const company = useExternalCompany(companyId);
  const update = useUpdateCompany(companyId);

  if (company.isPending) {
    return (
      <Page width="form">
        <LoadingState />
      </Page>
    );
  }
  if (company.isError) {
    return (
      <Page width="form">
        <ErrorState
          message={t(externalJobErrorKey(company.error))}
          onRetry={() => void company.refetch()}
        />
      </Page>
    );
  }
  const data = company.data;
  return (
    <Page width="form">
      <PageHeader
        breadcrumbs={crumbs}
        title={<BidiText>{data.display_name}</BidiText>}
        documentTitle={data.display_name}
      />
      <Panel title={t("externalJobs.companies.detailsTitle")}>
        <CompanyNameForm
          key={data.updated_at}
          initial={data.display_name}
          submitLabel={t("externalJobs.form.save")}
          onSubmit={async (name) => {
            await update.mutateAsync(name);
            toast({ message: t("externalJobs.companies.saved") });
          }}
        />
      </Panel>
      <Panel title={t("externalJobs.sources.title")}>
        {data.sources.length === 0 ? (
          <EmptyState title={t("externalJobs.sources.empty")} />
        ) : (
          <ul className="flex flex-col gap-3">
            {data.sources.map((source) => (
              <SourceCard key={source.id} company={data} source={source} />
            ))}
          </ul>
        )}
      </Panel>
      <Panel title={t("externalJobs.sources.addTitle")}>
        <AddSourceForm companyId={companyId} />
      </Panel>
    </Page>
  );
}

/** Company create (`.../companies/new`) or a company with its Sources and approval (23.2, 23.3). */
export function AdminExternalSourceFormPage() {
  const { companyId } = useParams();
  return companyId ? <EditCompany companyId={companyId} /> : <CreateCompany />;
}

export default AdminExternalSourceFormPage;
