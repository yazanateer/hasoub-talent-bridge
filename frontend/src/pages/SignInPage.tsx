import { zodResolver } from "@hookform/resolvers/zod";
import { useEffect, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";
import { z } from "zod";

import { AuthLink } from "@/components/auth/AuthLink";
import { GoogleSignInButton } from "@/components/auth/GoogleSignInButton";
import { OrDivider } from "@/components/auth/OrDivider";
import { ResendVerification } from "@/components/auth/ResendVerification";
import { AuthCard } from "@/components/layout/AuthCard";
import { FormField, SubmitButton } from "@/components/patterns/FormField";
import { Input } from "@/components/ui/input";
import { errorCode } from "@/lib/auth/authApi";
import { useAuthOptions } from "@/lib/auth/authOptions";
import { FORGOT_PASSWORD_PATH, REGISTER_PATH } from "@/lib/auth/paths";
import {
  clearSessionExpiredNotice,
  hasSessionExpiredNotice,
} from "@/lib/auth/refresh";
import { clearIntent } from "@/lib/auth/returnIntent";
import {
  peekReturnLocation,
  postSignInDestination,
  sanitizeReturnLocation,
  takeReturnLocation,
} from "@/lib/auth/returnLocation";
import { useSession } from "@/lib/auth/useSession";

const schema = z.object({
  email: z.string().trim().min(1, "signIn.errors.emailRequired"),
  password: z.string().min(1, "signIn.errors.passwordRequired"),
});

type SignInForm = z.infer<typeof schema>;

const KNOWN_ERRORS = new Set([
  "invalid_credentials",
  "verification_required",
  "account_disabled",
]);

function signInErrorKey(error: unknown): string {
  const code = errorCode(error);
  return code && KNOWN_ERRORS.has(code)
    ? `signIn.errors.${code}`
    : "signIn.errors.generic";
}

/**
 * Sign-in inside the public layout, with links to registration and password
 * reset, the session-expired notice (4.4), a resend action for an unverified
 * account (2.8) and the post-sign-in destination rule (4.7, 4.8).
 */
export function SignInPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const { signIn, signInError, isSigningIn } = useSession();
  const [expired] = useState(hasSessionExpiredNotice);
  useEffect(() => clearSessionExpiredNotice(), []);
  const {
    register,
    handleSubmit,
    getValues,
    formState: { errors },
  } = useForm<SignInForm>({ resolver: zodResolver(schema) });

  const from = (location.state as { from?: string } | null)?.from;
  const options = useAuthOptions();

  const onSubmit = handleSubmit(async (values) => {
    if (isSigningIn) return;
    try {
      const account = await signIn(values);
      // The pair is only consumed on success; a failed attempt keeps it.
      const stored = takeReturnLocation();
      // A Referrer or HL_Admin never continues an Intent (3.6, 4.6).
      if (account.role !== "Candidate") clearIntent();
      const destination = postSignInDestination(account.role, stored ?? from);
      void navigate(destination, { replace: true });
    } catch {
      // Rendered from signInError below.
    }
  });

  const failureCode = signInError ? errorCode(signInError) : undefined;

  return (
    <AuthCard
      title={t("signIn.title")}
      footer={
        <p>
          {t("auth.links.noAccount")}{" "}
          <AuthLink to={REGISTER_PATH}>{t("auth.links.register")}</AuthLink>
        </p>
      }
    >
      {expired && (
        <p
          role="status"
          data-testid="session-expired"
          className="bg-brand-soft text-brand-soft-foreground rounded-md border border-current/20 p-3 text-sm"
        >
          {t("auth.expired")}
        </p>
      )}
      {options.google && (
        <>
          <GoogleSignInButton
            intent="sign_in"
            returnTo={
              peekReturnLocation() ? null : sanitizeReturnLocation(from)
            }
          />
          <OrDivider />
        </>
      )}
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <FormField
          id="email"
          label={t("signIn.email")}
          required
          error={errors.email?.message && t(errors.email.message)}
        >
          {(control) => (
            <Input
              {...control}
              type="email"
              autoComplete="email"
              dir="ltr"
              className="h-9"
              {...register("email")}
            />
          )}
        </FormField>
        <FormField
          id="password"
          label={t("signIn.password")}
          required
          error={errors.password?.message && t(errors.password.message)}
        >
          {(control) => (
            <Input
              {...control}
              type="password"
              autoComplete="current-password"
              className="h-9"
              {...register("password")}
            />
          )}
        </FormField>
        <div className="-mt-2 text-sm">
          <AuthLink to={FORGOT_PASSWORD_PATH}>{t("auth.forgot.link")}</AuthLink>
        </div>
        {signInError ? (
          <div
            role="alert"
            className="border-destructive/40 flex flex-col gap-3 rounded-md border p-3 text-sm"
          >
            <p className="text-destructive">{t(signInErrorKey(signInError))}</p>
            {failureCode === "verification_required" && (
              <>
                <p>{t("auth.unverified")}</p>
                <ResendVerification email={getValues("email").trim()} />
              </>
            )}
          </div>
        ) : null}
        <SubmitButton
          pending={isSigningIn}
          pendingLabel={t("signIn.submitting")}
        >
          {t("signIn.submit")}
        </SubmitButton>
      </form>
    </AuthCard>
  );
}

export default SignInPage;
