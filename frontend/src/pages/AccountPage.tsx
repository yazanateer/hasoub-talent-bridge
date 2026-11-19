import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { useSession } from "@/lib/auth/useSession";
import { CANDIDATE_PROFILE_PATH } from "@/lib/candidates/paths";
import { CANDIDATE_JOBS_PATH, REFERRER_JOBS_PATH } from "@/lib/jobs/paths";
import { REFERRER_PROFILE_PATH } from "@/lib/referrers/paths";
import { REFERRER_THREADS_PATH } from "@/lib/threads/paths";

export function AccountPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { session, signOut } = useSession();

  if (!session) return null;

  const onSignOut = async () => {
    await signOut();
    void navigate(SIGN_IN_PATH, { replace: true });
  };

  return (
    <main className="mx-auto flex min-h-screen max-w-md flex-col justify-center gap-4 p-6">
      <h1 className="text-2xl font-semibold">{t("account.title")}</h1>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
        <dt className="font-medium">{t("account.email")}</dt>
        <dd dir="ltr" className="text-start">
          {session.email}
        </dd>
        <dt className="font-medium">{t("account.role")}</dt>
        <dd>{t(`roles.${session.role}`)}</dd>
      </dl>
      {session.role === "Candidate" && (
        <Link
          to={CANDIDATE_PROFILE_PATH}
          className="text-primary underline-offset-4 hover:underline"
        >
          {t("account.candidateProfile")}
        </Link>
      )}
      {session.role === "Candidate" && (
        <Link
          to={CANDIDATE_JOBS_PATH}
          className="text-primary underline-offset-4 hover:underline"
        >
          {t("jobs.candidate.title")}
        </Link>
      )}
      {session.role === "Referrer" && (
        <>
          <Link
            to={REFERRER_PROFILE_PATH}
            className="text-primary underline-offset-4 hover:underline"
          >
            {t("referrer.profile.title")}
          </Link>
          <Link
            to={REFERRER_JOBS_PATH}
            className="text-primary underline-offset-4 hover:underline"
          >
            {t("jobs.referrer.title")}
          </Link>
          <Link
            to={REFERRER_THREADS_PATH}
            className="text-primary underline-offset-4 hover:underline"
          >
            {t("threads.referrer.nav")}
          </Link>
        </>
      )}
      <Button variant="outline" onClick={() => void onSignOut()}>
        {t("account.signOut")}
      </Button>
    </main>
  );
}

export default AccountPage;
