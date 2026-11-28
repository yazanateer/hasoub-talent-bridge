import { useTranslation } from "react-i18next";
import { Navigate, useLocation, useNavigate } from "react-router";

import { CandidateProfileForm } from "@/components/CandidateProfileForm";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { LoadingState } from "@/components/patterns/PageStates";
import { takeReturnLocation } from "@/lib/auth/returnLocation";
import { CANDIDATE_PROFILE_PATH } from "@/lib/candidates/paths";
import { CANDIDATE_JOBS_PATH } from "@/lib/jobs/paths";
import {
  useCandidateRecord,
  useRegisterCandidate,
} from "@/lib/candidates/useCandidate";

export function CandidateRegistrationPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  // Google's display name after a sign-up with Google; the person can change it.
  const prefillName = (location.state as { prefillName?: string } | null)
    ?.prefillName;
  const record = useCandidateRecord();
  const registerCandidate = useRegisterCandidate();

  if (record.isPending) {
    return (
      <Page width="form">
        <LoadingState />
      </Page>
    );
  }
  // A declined candidate may re-register; anyone else already has a record.
  if (record.data && record.data.lifecycle_state !== "Declined") {
    return <Navigate to={CANDIDATE_PROFILE_PATH} replace />;
  }

  return (
    <Page width="form">
      <PageHeader
        title={t("candidate.register.title")}
        description={t("candidate.register.intro")}
      />
      <div className="bg-card wide:p-6 rounded-lg border p-4">
        <CandidateProfileForm
          {...(prefillName ? { suggestedName: prefillName } : {})}
          submitLabel={t("candidate.register.submit")}
          submittingLabel={t("candidate.register.submitting")}
          onSubmit={async (profile) => {
            await registerCandidate.mutateAsync(profile);
            // Back to the job chosen on the public board, if any (public-job-board 3.4).
            const back = takeReturnLocation();
            void navigate(
              back?.startsWith(`${CANDIDATE_JOBS_PATH}/`)
                ? back
                : CANDIDATE_PROFILE_PATH,
              { replace: true },
            );
          }}
        />
      </div>
    </Page>
  );
}

export default CandidateRegistrationPage;
