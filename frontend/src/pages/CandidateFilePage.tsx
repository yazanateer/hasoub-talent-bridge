import { useTranslation } from "react-i18next";

import { DeletionRequestCard } from "@/components/candidateFile/DeletionRequestCard";
import { FileCvSection } from "@/components/candidateFile/FileCvSection";
import { FileSections } from "@/components/candidateFile/FileSections";
import { FileTimeline } from "@/components/candidateFile/FileTimeline";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { CandidateThreadsSection } from "@/components/threads/CandidateThreadsSection";
import {
  errorMessage,
  FILE_ERRORS,
} from "@/lib/candidateFile/candidateFileApi";
import { useOwnCandidateFile } from "@/lib/candidateFile/useCandidateFile";

/** Bordered panel around each existing file section (requirement 9.7). */
const SECTION = "bg-card flex flex-col gap-4 rounded-lg border p-4 wide:p-6";

/**
 * The Candidate's own file (Requirement 17). Built only from CandidateFileSelf,
 * which has no notes, audit log or admin field; the server enforces the rule.
 */
export function CandidateFilePage() {
  const { t } = useTranslation();
  const file = useOwnCandidateFile();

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

  const { profile, cv, timeline, deletion_request } = file.data;
  return (
    <Page>
      <PageHeader
        title={t("file.selfTitle")}
        description={t("file.selfIntro")}
      />
      <div className={SECTION}>
        <FileSections record={profile} />
      </div>
      <div className={SECTION}>
        <FileCvSection
          versions={cv?.versions ?? []}
          currentFacts={cv?.current_facts ?? null}
        />
      </div>
      <div className={SECTION}>
        <CandidateThreadsSection />
      </div>
      <div className={SECTION}>
        <FileTimeline entries={timeline} />
      </div>
      <DeletionRequestCard request={deletion_request} />
    </Page>
  );
}

export default CandidateFilePage;
