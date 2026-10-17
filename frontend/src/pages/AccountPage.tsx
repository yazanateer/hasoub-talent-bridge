import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { useSession } from "@/lib/auth/useSession";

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
      <Button variant="outline" onClick={() => void onSignOut()}>
        {t("account.signOut")}
      </Button>
    </main>
  );
}

export default AccountPage;
