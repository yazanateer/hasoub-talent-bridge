import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { SignInMethodsPanel } from "@/components/auth/SignInMethodsPanel";
import { JobAlertSettingPanel } from "@/components/jobAlerts/JobAlertSettingPanel";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { Panel } from "@/components/patterns/Panel";
import { Button } from "@/components/ui/button";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { useSession } from "@/lib/auth/useSession";

/**
 * Email, Role and sign-out, and how the Account signs in (google-sign-in 4.3);
 * a Candidate also sets their job alerts here (job-alerts 4.1). Every other
 * destination is in the nav (8.11).
 */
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
    <Page width="form">
      <PageHeader title={t("account.title")} />
      <Panel title={t("account.details")}>
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
          <dt className="text-muted-foreground">{t("account.email")}</dt>
          <dd dir="ltr" className="text-start font-medium">
            {session.email}
          </dd>
          <dt className="text-muted-foreground">{t("account.role")}</dt>
          <dd className="font-medium">{t(`roles.${session.role}`)}</dd>
        </dl>
        <Button
          variant="outline"
          size="lg"
          className="self-start"
          onClick={() => void onSignOut()}
        >
          {t("account.signOut")}
        </Button>
      </Panel>
      {session.role === "Candidate" ? <JobAlertSettingPanel /> : null}
      <SignInMethodsPanel />
    </Page>
  );
}

export default AccountPage;
