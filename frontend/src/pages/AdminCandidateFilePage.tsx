import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";

import { AuditLogTable } from "@/components/candidateFile/AuditLogTable";
import { FileCvSection } from "@/components/candidateFile/FileCvSection";
import { FileSections } from "@/components/candidateFile/FileSections";
import { FileTimeline } from "@/components/candidateFile/FileTimeline";
import { NotesPanel } from "@/components/candidateFile/NotesPanel";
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
import { adminCandidatePath } from "@/lib/candidates/paths";

const TABS = ["file", "notes", "threads", "audit"] as const;
type Tab = (typeof TABS)[number];

/** The complete candidate file for HL_Admins (Requirement 16). */
export function AdminCandidateFilePage() {
  const { t } = useTranslation();
  const { recordId = "" } = useParams();
  const { session } = useSession();
  const file = useAdminCandidateFile(recordId);
  const openFile = useAdminCvFileUrl(recordId);
  const [tab, setTab] = useState<Tab>("file");

  if (file.isPending) {
    return (
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  if (file.isError) {
    const { key } = errorMessage("file", FILE_ERRORS, file.error);
    return (
      <p role="alert" className="text-destructive p-6">
        {t(key)}
      </p>
    );
  }

  const { record, cv, notes, timeline, deletion_request } = file.data;
  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 p-6">
      <Link
        to={adminCandidatePath(recordId)}
        className="text-primary underline-offset-4 hover:underline"
      >
        {t("file.backToRecord")}
      </Link>
      <div className="flex flex-col gap-1">
        <p className="text-muted-foreground text-sm">{t("file.adminTitle")}</p>
        <h1 dir="auto" className="text-start text-2xl font-semibold">
          {record.full_name}
        </h1>
      </div>
      <div role="tablist" className="flex gap-2 border-b">
        {TABS.map((value) => (
          <button
            key={value}
            type="button"
            role="tab"
            aria-selected={tab === value}
            onClick={() => setTab(value)}
            className={`-mb-px border-b-2 px-3 py-2 ${
              tab === value
                ? "border-primary font-semibold"
                : "text-muted-foreground border-transparent"
            }`}
          >
            {t(`file.tabs.${value}`)}
          </button>
        ))}
      </div>
      {tab === "file" && (
        <div role="tabpanel" className="flex flex-col gap-6">
          <FileSections record={record} />
          {deletion_request && (
            <p className="rounded-lg border p-3">
              <span className="font-medium">{t("file.sections.deletion")}</span>{" "}
              {t("file.deletionStatus", {
                status: t(`deletion.status.${deletion_request.status}`),
              })}
            </p>
          )}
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
          <FileTimeline entries={timeline} />
        </div>
      )}
      {tab === "notes" && (
        <div role="tabpanel">
          <NotesPanel
            recordId={recordId}
            notes={notes}
            currentAccountId={session?.id}
          />
        </div>
      )}
      {tab === "threads" && (
        <div role="tabpanel">
          <AdminCandidateThreadsPanel recordId={recordId} />
        </div>
      )}
      <div role="tabpanel" hidden={tab !== "audit"}>
        <AuditLogTable recordId={recordId} enabled={tab === "audit"} />
      </div>
    </main>
  );
}

export default AdminCandidateFilePage;
