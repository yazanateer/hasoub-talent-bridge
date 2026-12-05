import { Plus } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { ExternalJobsTabs } from "@/components/externalJobs/ExternalJobsTabs";
import { RunError } from "@/components/externalJobs/RunError";
import { RunOutcomeBadge } from "@/components/externalJobs/RunOutcomeBadge";
import { SourceStatusBadge } from "@/components/externalJobs/SourceStatusBadge";
import { formatDateTime } from "@/components/jobs/format";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ConfirmDialog } from "@/components/patterns/ConfirmDialog";
import { type Column, DataTable } from "@/components/patterns/DataTable";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { TableLink } from "@/components/patterns/TableLink";
import { useToast } from "@/components/patterns/toastContext";
import { Button, buttonVariants } from "@/components/ui/button";
import { externalJobErrorKey } from "@/lib/externalJobs/errors";
import type {
  ExternalCompany,
  ExternalSource,
} from "@/lib/externalJobs/externalJobsApi";
import {
  ADMIN_EXTERNAL_COMPANY_NEW_PATH,
  adminExternalCompanyPath,
} from "@/lib/externalJobs/paths";
import {
  useDisableSource,
  useEnableSource,
  useExternalCompanies,
} from "@/lib/externalJobs/useExternalJobs";

interface SourceRow {
  company: ExternalCompany;
  source: ExternalSource | null;
}

/** One row per Source; a company without a Source still gets one row. */
function rowsOf(companies: readonly ExternalCompany[]): SourceRow[] {
  return companies.flatMap((company): SourceRow[] =>
    company.sources.length === 0
      ? [{ company, source: null }]
      : company.sources.map((source) => ({ company, source })),
  );
}

function LastRun({ source }: { source: ExternalSource }) {
  const { t, i18n } = useTranslation();
  const run = source.last_source_run;
  if (!run) {
    return (
      <span className="text-muted-foreground">
        {t("externalJobs.companies.neverRun")}
      </span>
    );
  }
  return (
    <div className="flex flex-col gap-1">
      <RunOutcomeBadge outcome={run.outcome} />
      <span className="text-muted-foreground text-xs">
        {formatDateTime(run.ended_at, i18n.language)}
      </span>
      <RunError category={run.error_category} message={run.error_message} />
    </div>
  );
}

function SourceActions({
  company,
  source,
}: {
  company: ExternalCompany;
  source: ExternalSource;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const disable = useDisableSource();
  const enable = useEnableSource();
  const ref = { companyId: company.id, sourceId: source.id };
  const onError = (error: unknown) =>
    toast({ tone: "error", message: t(externalJobErrorKey(error)) });
  if (source.enabled) {
    return (
      <ConfirmDialog
        trigger={
          <Button
            type="button"
            variant="outline"
            disabled={disable.isPending}
            className="min-h-11"
          >
            {t("externalJobs.companies.disable")}
          </Button>
        }
        title={t("externalJobs.companies.disableTitle")}
        description={t("externalJobs.companies.disableDescription", {
          company: company.display_name,
          source: source.source_identifier,
        })}
        actionLabel={t("externalJobs.companies.disable")}
        destructive
        onConfirm={() =>
          disable.mutate(ref, {
            onSuccess: () =>
              toast({ message: t("externalJobs.companies.disabled") }),
            onError,
          })
        }
      />
    );
  }
  if (!source.latest_approval) return null; // approval happens on the company page
  return (
    <Button
      type="button"
      variant="outline"
      className="min-h-11"
      disabled={enable.isPending}
      onClick={() =>
        enable.mutate(ref, {
          onSuccess: () =>
            toast({ message: t("externalJobs.companies.enabled") }),
          onError,
        })
      }
    >
      {t("externalJobs.companies.enable")}
    </Button>
  );
}

/** External_Companies with their Sources, state and last read (23.1, 23.4, 23.5). */
export function AdminExternalCompaniesPage() {
  const { t } = useTranslation();
  const companies = useExternalCompanies();

  const columns: Column<SourceRow>[] = [
    {
      id: "company",
      header: t("externalJobs.companies.company"),
      cell: ({ company }) => (
        <TableLink to={adminExternalCompanyPath(company.id)}>
          <BidiText>{company.display_name}</BidiText>
        </TableLink>
      ),
    },
    {
      id: "source",
      header: t("externalJobs.companies.source"),
      cell: ({ source }) =>
        source ? (
          <div className="flex flex-col gap-0.5">
            <span>{t(`externalJobs.provider.${source.provider}`)}</span>
            <span dir="ltr" className="text-muted-foreground text-xs break-all">
              {source.source_identifier}
            </span>
          </div>
        ) : (
          <span className="text-muted-foreground">
            {t("externalJobs.companies.noSources")}
          </span>
        ),
    },
    {
      id: "status",
      header: t("externalJobs.companies.status"),
      cell: ({ source }) => source && <SourceStatusBadge source={source} />,
    },
    {
      id: "lastRun",
      header: t("externalJobs.companies.lastRun"),
      className: "min-w-48",
      cell: ({ source }) => source && <LastRun source={source} />,
    },
    {
      id: "actions",
      header: (
        <span className="sr-only">{t("externalJobs.companies.actions")}</span>
      ),
      cell: ({ company, source }) =>
        source && <SourceActions company={company} source={source} />,
    },
  ];

  const addCompany = (
    <Link
      to={ADMIN_EXTERNAL_COMPANY_NEW_PATH}
      className={buttonVariants({ size: "lg", className: "min-h-11" })}
    >
      <Plus aria-hidden="true" data-icon="inline-start" />
      {t("externalJobs.companies.add")}
    </Link>
  );

  return (
    <Page>
      <PageHeader
        title={t("externalJobs.title")}
        description={t("externalJobs.description")}
        actions={addCompany}
      />
      <ExternalJobsTabs />
      {companies.isPending ? (
        <LoadingState />
      ) : companies.isError ? (
        <ErrorState
          message={t(externalJobErrorKey(companies.error))}
          onRetry={() => void companies.refetch()}
        />
      ) : companies.data.length === 0 ? (
        <EmptyState
          title={t("externalJobs.companies.empty")}
          description={t("externalJobs.companies.emptyHint")}
          action={addCompany}
        />
      ) : (
        <DataTable
          caption={t("externalJobs.companies.caption")}
          columns={columns}
          rows={rowsOf(companies.data)}
          rowKey={(row) => row.source?.id ?? row.company.id}
          testId="external-companies"
          rowTestId="external-source-row"
        />
      )}
    </Page>
  );
}

export default AdminExternalCompaniesPage;
