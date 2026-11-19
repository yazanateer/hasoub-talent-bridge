import { useTranslation } from "react-i18next";

import { DeletionRequestCard } from "@/components/candidateFile/DeletionRequestCard";
import { FileCvSection } from "@/components/candidateFile/FileCvSection";
import { FileSections } from "@/components/candidateFile/FileSections";
import { FileTimeline } from "@/components/candidateFile/FileTimeline";
import { CandidateThreadsSection } from "@/components/threads/CandidateThreadsSection";
import {
  errorMessage,
  FILE_ERRORS,
} from "@/lib/candidateFile/candidateFileApi";
import { useOwnCandidateFile } from "@/lib/candidateFile/useCandidateFile";

/**
 * The Candidate's own file (Requirement 17). Built only from CandidateFileSelf,
 * which has no notes, audit log or admin field; the server enforces the rule.
 */
export function CandidateFilePage() {
  const { t } = useTranslation();
  const file = useOwnCandidateFile();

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

  const { profile, cv, timeline, deletion_request } = file.data;
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-6 p-6">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">{t("file.selfTitle")}</h1>
        <p className="text-muted-foreground">{t("file.selfIntro")}</p>
      </div>
      <FileSections record={profile} />
      <FileCvSection
        versions={cv?.versions ?? []}
        currentFacts={cv?.current_facts ?? null}
      />
      <CandidateThreadsSection />
      <FileTimeline entries={timeline} />
      <DeletionRequestCard request={deletion_request} />
    </main>
  );
}

export default CandidateFilePage;
