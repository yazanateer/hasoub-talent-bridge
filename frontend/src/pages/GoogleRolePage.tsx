import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate, useLocation, useNavigate } from "react-router";

import { AuthLink } from "@/components/auth/AuthLink";
import { AuthCard } from "@/components/layout/AuthCard";
import { FormError, SubmitButton } from "@/components/patterns/FormField";
import type { SelfServiceRole } from "@/lib/auth/authApi";
import { chooseGoogleRole, googleErrorKey } from "@/lib/auth/googleApi";
import { googleLanding } from "@/lib/auth/googleLanding";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { useSession } from "@/lib/auth/useSession";

const ROLES: readonly SelfServiceRole[] = ["Candidate", "Referrer"];

interface RoleState {
  ticket?: string;
  name?: string | null;
}

/**
 * The Role choice after a first sign-in with Google from the sign-in page
 * (google-sign-in 3.2): Candidate or Referrer, never HL_Admin. Reached only
 * with the one-time ticket the callback received.
 */
export function GoogleRolePage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const { signInWithTokens } = useSession();
  const { ticket, name } = (location.state as RoleState | null) ?? {};
  const [role, setRole] = useState<SelfServiceRole | null>(null);
  const [missing, setMissing] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!ticket) return <Navigate to={SIGN_IN_PATH} replace />;

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (pending || !ticket) return;
    if (!role) {
      setMissing(true);
      return;
    }
    setError(null);
    setPending(true);
    try {
      const outcome = await chooseGoogleRole({ ticket, role });
      if (!outcome.token) throw new Error("no session");
      const account = await signInWithTokens(outcome.token);
      const landing = googleLanding(account, {
        ...outcome,
        name: outcome.name ?? name ?? null,
      });
      void navigate(landing.to, { replace: true, state: landing.state });
    } catch (failure) {
      setError(googleErrorKey(failure));
      setPending(false);
    }
  }

  return (
    <AuthCard
      title={t("auth.google.chooseRole.title")}
      description={t("auth.google.chooseRole.description")}
      footer={<AuthLink to={SIGN_IN_PATH}>{t("auth.links.signIn")}</AuthLink>}
    >
      <form
        noValidate
        onSubmit={(event) => void submit(event)}
        className="flex flex-col gap-4"
      >
        <fieldset
          className="flex flex-col gap-2"
          aria-invalid={missing && !role ? true : undefined}
        >
          <legend className="mb-1.5 text-sm font-medium">
            {t("auth.register.role")}
          </legend>
          <div className="wide:grid-cols-2 grid gap-2">
            {ROLES.map((option) => (
              <label
                key={option}
                className="has-checked:border-brand has-checked:bg-brand-soft has-focus-visible:ring-ring flex cursor-pointer items-start gap-2 rounded-md border p-3 has-focus-visible:ring-3"
              >
                <input
                  type="radio"
                  name="role"
                  value={option}
                  className="accent-brand mt-1"
                  checked={role === option}
                  onChange={() => setRole(option)}
                />
                <span className="flex flex-col">
                  <span className="text-sm font-medium">
                    {t(`auth.register.roles.${option}`)}
                  </span>
                  <span className="text-muted-foreground text-xs">
                    {t(`auth.register.roles.${option}Help`)}
                  </span>
                </span>
              </label>
            ))}
          </div>
          <p className="text-muted-foreground text-sm">
            {t("auth.register.roleHelp")}
          </p>
          {missing && !role && (
            <p aria-live="polite" className="text-destructive text-sm">
              {t("auth.register.roleRequired")}
            </p>
          )}
        </fieldset>
        <FormError message={error ? t(error) : undefined} />
        <SubmitButton
          pending={pending}
          pendingLabel={t("auth.google.chooseRole.submitting")}
          variant="brand"
        >
          {t("auth.google.chooseRole.submit")}
        </SubmitButton>
      </form>
    </AuthCard>
  );
}

export default GoogleRolePage;
