import { useTranslation } from "react-i18next";

import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { CandidateThreadsSection } from "@/components/threads/CandidateThreadsSection";

/**
 * The Candidate's thread list as its own page (gap G4), so "Threads" has a
 * destination; it renders the existing section unchanged.
 */
export function CandidateThreadsPage() {
  const { t } = useTranslation();
  return (
    <Page width="form">
      <PageHeader
        title={t("pageTitles.candidateThreads")}
        description={t("threads.candidate.pageDescription")}
      />
      <div className="bg-card wide:p-6 rounded-lg border p-4">
        <CandidateThreadsSection />
      </div>
    </Page>
  );
}

export default CandidateThreadsPage;
