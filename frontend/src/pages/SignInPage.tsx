import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { errorCode } from "@/lib/auth/authApi";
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

const inputClass =
  "h-9 w-full rounded-lg border border-input bg-background px-3 text-start outline-none focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive";

export function SignInPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const { signIn, signInError, isSigningIn } = useSession();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<SignInForm>({ resolver: zodResolver(schema) });

  const from = (location.state as { from?: string } | null)?.from ?? "/account";

  const onSubmit = handleSubmit(async (values) => {
    try {
      await signIn(values);
      void navigate(from, { replace: true });
    } catch {
      // Rendered from signInError below.
    }
  });

  return (
    <main className="mx-auto flex min-h-screen max-w-sm flex-col justify-center gap-6 p-6">
      <h1 className="text-2xl font-semibold">{t("signIn.title")}</h1>
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <div className="flex flex-col gap-1.5">
          <label htmlFor="email" className="text-sm font-medium">
            {t("signIn.email")}
          </label>
          <input
            id="email"
            type="email"
            autoComplete="email"
            dir="ltr"
            aria-invalid={errors.email ? true : undefined}
            className={inputClass}
            {...register("email")}
          />
          {errors.email?.message && (
            <p className="text-destructive text-sm">
              {t(errors.email.message)}
            </p>
          )}
        </div>
        <div className="flex flex-col gap-1.5">
          <label htmlFor="password" className="text-sm font-medium">
            {t("signIn.password")}
          </label>
          <input
            id="password"
            type="password"
            autoComplete="current-password"
            aria-invalid={errors.password ? true : undefined}
            className={inputClass}
            {...register("password")}
          />
          {errors.password?.message && (
            <p className="text-destructive text-sm">
              {t(errors.password.message)}
            </p>
          )}
        </div>
        {signInError ? (
          <p role="alert" className="text-destructive text-sm">
            {t(signInErrorKey(signInError))}
          </p>
        ) : null}
        <Button type="submit" disabled={isSigningIn}>
          {isSigningIn ? t("signIn.submitting") : t("signIn.submit")}
        </Button>
      </form>
    </main>
  );
}

export default SignInPage;
