import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate } from "react-router";

import { BidiText } from "@/components/BidiText";
import { CandidateProfileForm } from "@/components/CandidateProfileForm";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { StatusBadge } from "@/components/patterns/StatusBadge";
import { EDITABLE_STATES } from "@/lib/candidates/candidatesApi";
import {
  CANDIDATE_CV_PATH,
  CANDIDATE_FILE_PATH,
  CANDIDATE_REGISTER_PATH,
} from "@/lib/candidates/paths";
import { CANDIDATE_SCHEDULING_PATH } from "@/lib/scheduling/paths";
import {
  useCandidateRecord,
  useUpdateProfile,
} from "@/lib/candidates/useCandidate";

export function CandidateProfilePage() {
  const { t } = useTranslation();
  const record = useCandidateRecord();
  const updateProfile = useUpdateProfile();
  const [saved, setSaved] = useState(false);

  if (record.isPending) {
    return (
      <Page width="form">
        <LoadingState />
      </Page>
    );
  }
  if (record.isError) {
    return (
      <Page width="form">
        <ErrorState
          message={t("candidate.errors.generic")}
          onRetry={() => void record.refetch()}
        />
      </Page>
    );
  }
  if (!record.data) {
    return <Navigate to={CANDIDATE_REGISTER_PATH} replace />;
  }

  const candidate = record.data;
  const editable = EDITABLE_STATES.has(candidate.lifecycle_state);

  const link =
    "text-brand text-sm font-medium underline-offset-4 hover:underline";

  return (
    <Page width="form">
      <PageHeader
        title={t("candidate.profile.title")}
        meta={
          <>
            <span className="font-medium">{t("candidate.profile.status")}</span>
            <StatusBadge
              kind="lifecycle"
              value={candidate.lifecycle_state}
              testId="lifecycle-state"
            />
          </>
        }
      />
      <nav
        aria-label={t("candidate.profile.title")}
        className="flex flex-wrap gap-x-6 gap-y-2"
      >
        <Link to={CANDIDATE_CV_PATH} className={link}>
          {t("candidate.profile.cvLink")}
        </Link>
        <Link to={CANDIDATE_SCHEDULING_PATH} className={link}>
          {t("scheduling.nav")}
        </Link>
        <Link to={CANDIDATE_FILE_PATH} className={link}>
          {t("file.selfLink")}
        </Link>
      </nav>
      {candidate.lifecycle_state === "Declined" && (
        <Panel title={t("candidate.profile.declined")}>
          {candidate.decline_message && (
            <BidiText block className="whitespace-pre-line">
              {candidate.decline_message}
            </BidiText>
          )}
          <Link to={CANDIDATE_REGISTER_PATH} className={link}>
            {t("candidate.profile.reRegister")}
          </Link>
        </Panel>
      )}
      {editable ? (
        <div className="bg-card wide:p-6 flex flex-col gap-4 rounded-lg border p-4">
          {saved && (
            <p role="status" className="text-sm">
              {t("candidate.profile.saved")}
            </p>
          )}
          <CandidateProfileForm
            key={candidate.updated_at}
            initial={candidate}
            submitLabel={t("candidate.profile.save")}
            submittingLabel={t("candidate.profile.saving")}
            onSubmit={async (profile) => {
              setSaved(false);
              await updateProfile.mutateAsync(profile);
              setSaved(true);
            }}
          />
        </div>
      ) : (
        <p className="text-muted-foreground">
          {t("candidate.profile.readOnly")}
        </p>
      )}
    </Page>
  );
}

export default CandidateProfilePage;
