import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { AppShell } from "@/components/layout/AppShell";
import { PublicLayout } from "@/components/layout/PublicLayout";
import { LoadingState } from "@/components/patterns/PageStates";
import { buttonVariants } from "@/components/ui/button";
import { useSession } from "@/lib/auth/useSession";
import { landingPath } from "@/lib/routes/access";

/**
 * Not-found (requirement 5.15): inside the shell with a link to the Role's
 * landing page when signed in, in the public layout otherwise.
 */
export function NotFoundPage() {
  const { t } = useTranslation();
  const { session } = useSession();
  const home = session ? landingPath(session.role) : "/";
  return (
    <div className="mx-auto flex w-full max-w-xl flex-col items-start gap-4 px-4 py-16">
      <p className="text-muted-foreground text-sm font-semibold tabular-nums">
        404
      </p>
      <h1 className="wide:text-3xl text-2xl font-semibold tracking-tight">
        {t("notFound.title")}
      </h1>
      <p className="text-muted-foreground">{t("notFound.body")}</p>
      <Link to={home} className={buttonVariants({ size: "lg" })}>
        {session ? t("notFound.home") : t("notFound.publicHome")}
      </Link>
    </div>
  );
}

/** The catch-all route: picks the frame by session. */
export function NotFoundRoute() {
  const { session, isLoading } = useSession();
  if (isLoading) return <LoadingState />;
  return session ? (
    <AppShell>
      <NotFoundPage />
    </AppShell>
  ) : (
    <PublicLayout>
      <NotFoundPage />
    </PublicLayout>
  );
}

export default NotFoundRoute;
