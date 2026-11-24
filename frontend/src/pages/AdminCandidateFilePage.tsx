import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation, useParams } from "react-router";

import { BidiText } from "@/components/BidiText";
import { AuditLogTable } from "@/components/candidateFile/AuditLogTable";
import { FileCvSection } from "@/components/candidateFile/FileCvSection";
import { FileSections } from "@/components/candidateFile/FileSections";
import { FileTimeline } from "@/components/candidateFile/FileTimeline";
import { NotesPanel } from "@/components/candidateFile/NotesPanel";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { AdminCandidateThreadsPanel } from "@/components/threads/AdminCandidateThreadsPanel";
import { useSession } from "@/lib/auth/useSession";
import {
  errorMessage,
  FILE_ERRORS,
} from "@/lib/candidateFile/candidateFileApi";
import {
  useAdminCandidateFile,
  useAdminCvFileUrl,
} from "@/lib/candidateFile/useCandidateFile";
import { THREADS_ANCHOR } from "@/lib/candidates/paths";

const TABS = ["file", "notes", "threads", "audit"] as const;
type Tab = (typeof TABS)[number];

const SECTION = "bg-card flex flex-col gap-4 rounded-lg border p-4 wide:p-6";

/** The complete candidate file for HL_Admins (Requirement 16). */
export function AdminCandidateFilePage() {
  const { t } = useTranslation();
  const { recordId = "" } = useParams();
  const { session } = useSession();
  const file = useAdminCandidateFile(recordId);
  const openFile = useAdminCvFileUrl(recordId);
  const { hash } = useLocation();
  // `#threads` (from the record page, design 3.11) opens the Threads tab.
  const [tab, setTab] = useState<Tab>(
    hash === `#${THREADS_ANCHOR}` ? "threads" : "file",
  );
  const crumbs = useRouteBreadcrumbs();

  if (file.isPending) {
    return (
      <Page>
        <LoadingState />
      </Page>
    );
  }
  if (file.isError) {
    const { key } = errorMessage("file", FILE_ERRORS, file.error);
    return (
      <Page>
        <ErrorState message={t(key)} onRetry={() => void file.refetch()} />
      </Page>
    );
  }

  const { record, cv, notes, timeline, deletion_request } = file.data;
  return (
    <Page>
      <PageHeader
        breadcrumbs={crumbs}
        title={<BidiText>{record.full_name}</BidiText>}
        description={t("file.adminTitle")}
        documentTitle={record.full_name}
      />
      <div role="tablist" className="flex gap-1 overflow-x-auto border-b">
        {TABS.map((value) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={tab === value}
            onClick={() => setTab(value)}
            className={`focus-visible:ring-ring -mb-px border-b-2 px-3 py-2 text-sm whitespace-nowrap outline-none focus-visible:ring-3 ${
              tab === value
                ? "border-brand text-foreground font-semibold"
                : "text-muted-foreground hover:text-foreground border-transparent"
            }`}
          >
            {t(`file.tabs.${value}`)}
          </button>
        ))}
      </div>
      {tab === "file" && (
        <div role="tabpanel" className="flex flex-col gap-6">
          <div className={SECTION}>
            <FileSections record={record} />
          </div>
          {deletion_request && (
            <p className="bg-card rounded-lg border p-3">
              <span className="font-medium">{t("file.sections.deletion")}</span>{" "}
              {t("file.deletionStatus", {
                status: t(`deletion.status.${deletion_request.status}`),
              })}
            </p>
          )}
          <div className={SECTION}>
            <FileCvSection
              versions={cv.versions}
              currentFacts={cv.current_facts}
              opening={openFile.isPending}
              onOpenOriginal={async (versionId) => {
                // The link is time-limited, so a fresh one is minted on every click.
                const url = await openFile
                  .mutateAsync(versionId)
                  .catch(() => null);
                if (url) window.open(url, "_blank", "noopener");
              }}
            />
          </div>
          <div className={SECTION}>
            <FileTimeline entries={timeline} />
          </div>
        </div>
      )}
      {tab === "notes" && (
        <div role="tabpanel" className={SECTION}>
          <NotesPanel
            recordId={recordId}
            notes={notes}
            currentAccountId={session?.id}
          />
        </div>
      )}
      {tab === "threads" && (
        <div role="tabpanel" className={SECTION}>
          <AdminCandidateThreadsPanel recordId={recordId} />
        </div>
      )}
      <div role="tabpanel" hidden={tab !== "audit"} className={SECTION}>
        <AuditLogTable recordId={recordId} enabled={tab === "audit"} />
      </div>
    </Page>
  );
}

export default AdminCandidateFilePage;
