import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, Navigate } from "react-router";

import { CandidateProfileForm } from "@/components/CandidateProfileForm";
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
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  if (record.isError) {
    return (
      <p role="alert" className="text-destructive p-6">
        {t("candidate.errors.generic")}
      </p>
    );
  }
  if (!record.data) {
    return <Navigate to={CANDIDATE_REGISTER_PATH} replace />;
  }

  const candidate = record.data;
  const editable = EDITABLE_STATES.has(candidate.lifecycle_state);

  return (
    <main className="mx-auto flex min-h-screen max-w-lg flex-col gap-6 p-6">
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold">
          {t("candidate.profile.title")}
        </h1>
        <p>
          <span className="font-medium">{t("candidate.profile.status")}</span>{" "}
          <span data-testid="lifecycle-state">
            {t(`candidate.states.${candidate.lifecycle_state}`)}
          </span>
        </p>
        <Link
          to={CANDIDATE_CV_PATH}
          className="text-primary underline-offset-4 hover:underline"
        >
          {t("candidate.profile.cvLink")}
        </Link>
        <Link
          to={CANDIDATE_SCHEDULING_PATH}
          className="text-primary underline-offset-4 hover:underline"
        >
          {t("scheduling.nav")}
        </Link>
        <Link
          to={CANDIDATE_FILE_PATH}
          className="text-primary underline-offset-4 hover:underline"
        >
          {t("file.selfLink")}
        </Link>
      </div>
      {candidate.lifecycle_state === "Declined" && (
        <section className="flex flex-col gap-2 rounded-lg border p-4">
          <h2 className="font-semibold">{t("candidate.profile.declined")}</h2>
          {candidate.decline_message && (
            <p className="whitespace-pre-line">{candidate.decline_message}</p>
          )}
          <Link
            to={CANDIDATE_REGISTER_PATH}
            className="text-primary underline-offset-4 hover:underline"
          >
            {t("candidate.profile.reRegister")}
          </Link>
        </section>
      )}
      {editable ? (
        <>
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
        </>
      ) : (
        <p className="text-muted-foreground">
          {t("candidate.profile.readOnly")}
        </p>
      )}
    </main>
  );
}

export default CandidateProfilePage;
