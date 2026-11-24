import { ShieldX } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { buttonVariants } from "@/components/ui/button";
import { useSession } from "@/lib/auth/useSession";
import { landingPath } from "@/lib/routes/access";

/**
 * Shown inside the shell, with the user's own navigation, when the Role may
 * not open a page; the forbidden page is never mounted (5.14, 8.12).
 */
export function NotAuthorizedPage() {
  const { t } = useTranslation();
  const { session } = useSession();
  return (
    <Page width="form">
      <PageHeader title={t("notAuthorized.title")} />
      <div className="bg-card flex flex-col items-start gap-4 rounded-lg border p-6">
        <ShieldX aria-hidden="true" className="text-muted-foreground size-6" />
        <p className="text-muted-foreground">{t("notAuthorized.body")}</p>
        <Link
          to={session ? landingPath(session.role) : "/"}
          className={buttonVariants({ variant: "outline", size: "lg" })}
        >
          {t("notAuthorized.home")}
        </Link>
      </div>
    </Page>
  );
}

export default NotAuthorizedPage;
