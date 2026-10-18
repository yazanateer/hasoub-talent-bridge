import { useTranslation } from "react-i18next";
import { Navigate, useNavigate } from "react-router";

import { CandidateProfileForm } from "@/components/CandidateProfileForm";
import { CANDIDATE_PROFILE_PATH } from "@/lib/candidates/paths";
import {
  useCandidateRecord,
  useRegisterCandidate,
} from "@/lib/candidates/useCandidate";

export function CandidateRegistrationPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const record = useCandidateRecord();
  const registerCandidate = useRegisterCandidate();

  if (record.isPending) {
    return (
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  // A declined candidate may re-register; anyone else already has a record.
  if (record.data && record.data.lifecycle_state !== "Declined") {
    return <Navigate to={CANDIDATE_PROFILE_PATH} replace />;
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-lg flex-col gap-6 p-6">
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold">
          {t("candidate.register.title")}
        </h1>
        <p className="text-muted-foreground">{t("candidate.register.intro")}</p>
      </div>
      <CandidateProfileForm
        submitLabel={t("candidate.register.submit")}
        submittingLabel={t("candidate.register.submitting")}
        onSubmit={async (profile) => {
          await registerCandidate.mutateAsync(profile);
          void navigate(CANDIDATE_PROFILE_PATH, { replace: true });
        }}
      />
    </main>
  );
}

export default CandidateRegistrationPage;
