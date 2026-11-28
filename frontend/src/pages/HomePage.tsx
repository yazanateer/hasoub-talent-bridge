import { ArrowRight, Briefcase, UserPlus } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Link, Navigate } from "react-router";

import { PublicJobBoard } from "@/components/jobs/PublicJobBoard";
import { LoadingState } from "@/components/patterns/PageStates";
import { buttonVariants } from "@/components/ui/button";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { REGISTER_PATH } from "@/lib/auth/paths";
import { useSession } from "@/lib/auth/useSession";
import { landingPath } from "@/lib/routes/access";

const ROLE_CARDS = [
  { id: "candidate", icon: Briefcase },
  { id: "referrer", icon: UserPlus },
] as const;

/**
 * Public landing (requirements 4.9, 4.11): name, purpose sentence, sign-in
 * and register links, then the Public_Job_Board (public-job-board 1.1, 1.8),
 * whose only request is the public job list. A signed-in user goes to their
 * Role's landing page (5.1).
 */
export function HomePage() {
  const { t } = useTranslation();
  const { session, isLoading } = useSession();

  if (isLoading) return <LoadingState />;
  if (session) return <Navigate to={landingPath(session.role)} replace />;

  return (
    <>
      <section className="bg-primary text-primary-foreground">
        <div className="wide:py-16 mx-auto flex max-w-4xl flex-col items-center gap-6 px-4 py-12 text-center">
          <p className="rounded-full border border-current/30 px-3 py-1 text-xs font-medium tracking-wide">
            {t("landing.eyebrow")}
          </p>
          <h1 className="wide:text-5xl text-4xl font-bold tracking-tight">
            {t("app.title")}
          </h1>
          <p className="text-lg font-medium">{t("app.tagline")}</p>
          <p className="max-w-2xl text-base opacity-90">
            {t("landing.purpose")}
          </p>
          <div className="flex flex-wrap justify-center gap-3">
            <Link
              to={REGISTER_PATH}
              className={buttonVariants({ variant: "brand", size: "lg" })}
            >
              {t("landing.register")}
              <ArrowRight
                aria-hidden="true"
                data-icon="inline-end"
                className="rtl:-scale-x-100"
              />
            </Link>
            <Link
              to={SIGN_IN_PATH}
              className={buttonVariants({
                variant: "outline",
                size: "lg",
                className:
                  "border-primary-foreground/50! text-primary-foreground hover:bg-primary-foreground/10 hover:text-primary-foreground bg-transparent!",
              })}
            >
              {t("landing.signIn")}
            </Link>
          </div>
        </div>
      </section>
      <PublicJobBoard />
      <section
        aria-labelledby="landing-roles"
        className="wide:px-6 mx-auto flex w-full max-w-5xl flex-col gap-6 px-4 py-12"
      >
        <h2
          id="landing-roles"
          className="text-center text-2xl font-semibold tracking-tight"
        >
          {t("landing.rolesTitle")}
        </h2>
        <div className="wide:grid-cols-2 grid gap-4">
          {ROLE_CARDS.map(({ id, icon: Icon }) => (
            <article
              key={id}
              className="bg-card flex flex-col gap-3 rounded-lg border p-6"
            >
              <span className="bg-brand-soft text-brand-soft-foreground flex size-10 items-center justify-center rounded-md">
                <Icon aria-hidden="true" className="size-5" />
              </span>
              <p className="text-brand-soft-foreground text-xs font-semibold tracking-wide uppercase">
                {t(`landing.${id}.eyebrow`)}
              </p>
              <h3 className="text-lg font-semibold">
                {t(`landing.${id}.title`)}
              </h3>
              <p className="text-muted-foreground text-sm">
                {t(`landing.${id}.body`)}
              </p>
            </article>
          ))}
        </div>
      </section>
    </>
  );
}

export default HomePage;
