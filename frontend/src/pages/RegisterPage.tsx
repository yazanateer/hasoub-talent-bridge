import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { AuthLink } from "@/components/auth/AuthLink";
import { fieldMessages } from "@/components/auth/fieldMessages";
import { GoogleSignInButton } from "@/components/auth/GoogleSignInButton";
import { OrDivider } from "@/components/auth/OrDivider";
import { ResendVerification } from "@/components/auth/ResendVerification";
import { AuthCard } from "@/components/layout/AuthCard";
import {
  FormError,
  FormField,
  SubmitButton,
} from "@/components/patterns/FormField";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import {
  classifyAuthError,
  register as registerAccount,
  type RegisterInput,
  type SelfServiceRole,
} from "@/lib/auth/authApi";
import { useAuthOptions } from "@/lib/auth/authOptions";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import {
  emailSchema,
  PASSWORD_MAX_LENGTH,
  PASSWORD_MIN_LENGTH,
  passwordSchema,
} from "@/lib/auth/passwordPolicy";

const SELF_SERVICE_ROLES: readonly SelfServiceRole[] = [
  "Candidate",
  "Referrer",
];

const schema = z.object({
  email: emailSchema,
  password: passwordSchema,
  role: z.enum(SELF_SERVICE_ROLES, { message: "auth.register.roleRequired" }),
});
type Values = z.infer<typeof schema>;

/**
 * Account registration (requirement 1). Single-task form inside the public
 * layout; HL_Admin is never offered (1.3).
 */
export function RegisterPage() {
  const { t } = useTranslation();
  const [registered, setRegistered] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const mutation = useMutation({
    mutationFn: (input: RegisterInput) => registerAccount(input),
  });
  const options = useAuthOptions();
  const {
    register,
    handleSubmit,
    setError,
    resetField,
    getValues,
    trigger,
    formState: { errors },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    criteriaMode: "all",
  });

  const onSubmit = handleSubmit(async (values) => {
    if (mutation.isPending) return;
    setFormError(null);
    try {
      await mutation.mutateAsync(values);
      setRegistered(values.email.trim());
    } catch (error) {
      const failure = classifyAuthError(error);
      if (failure.kind === "conflict") {
        setError(
          "email",
          { message: "auth.register.emailTaken" },
          { shouldFocus: true },
        );
        resetField("password");
      } else if (
        failure.kind === "validation" &&
        failure.field === "password"
      ) {
        setError(
          "password",
          { message: "auth.password.rules.minLength" },
          { shouldFocus: true },
        );
      } else if (failure.kind === "validation" && failure.field === "email") {
        setError(
          "email",
          { message: "auth.errors.emailInvalid" },
          { shouldFocus: true },
        );
      } else if (failure.kind === "forbidden") {
        setFormError("auth.register.roleNotAllowed");
      } else {
        setFormError("auth.errors.generic");
      }
    }
  });

  const ruleParams = { min: PASSWORD_MIN_LENGTH, max: PASSWORD_MAX_LENGTH };

  // Google uses the Role chosen above; with none chosen, the field shows its
  // own error and nothing starts (google-sign-in 1.2, 3.1).
  const chosenRole = (): SelfServiceRole | undefined => {
    const role = getValues("role");
    if (role) return role;
    void trigger("role", { shouldFocus: true });
    return undefined;
  };

  if (registered) {
    return (
      <AuthCard
        title={t("auth.register.confirmTitle")}
        footer={<AuthLink to={SIGN_IN_PATH}>{t("auth.links.signIn")}</AuthLink>}
      >
        <p data-testid="register-confirmation">
          {t("auth.register.confirmBody", { email: "⁨" + registered + "⁩" })}
        </p>
        <ResendVerification email={registered} />
      </AuthCard>
    );
  }

  const passwordErrors = fieldMessages(errors.password);

  return (
    <AuthCard
      title={t("auth.register.title")}
      description={t("auth.register.description")}
      footer={
        <p>
          {t("auth.register.haveAccount")}{" "}
          <AuthLink to={SIGN_IN_PATH}>{t("auth.links.signIn")}</AuthLink>
        </p>
      }
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <fieldset
          className="flex flex-col gap-2"
          aria-describedby="register-role-help"
          aria-invalid={errors.role ? true : undefined}
        >
          <legend className="mb-1.5 text-sm font-medium">
            {t("auth.register.role")}
            <span aria-hidden="true" className="text-destructive">
              {" *"}
            </span>
            <span className="sr-only"> {t("forms.required")}</span>
          </legend>
          <div className="wide:grid-cols-2 grid gap-2">
            {SELF_SERVICE_ROLES.map((role) => (
              <label
                key={role}
                className="has-checked:border-brand has-checked:bg-brand-soft has-focus-visible:ring-ring flex cursor-pointer items-start gap-2 rounded-md border p-3 has-focus-visible:ring-3"
              >
                <input
                  type="radio"
                  value={role}
                  className="accent-brand mt-1"
                  {...register("role")}
                />
                <span className="flex flex-col">
                  <span className="text-sm font-medium">
                    {t(`auth.register.roles.${role}`)}
                  </span>
                  <span className="text-muted-foreground text-xs">
                    {t(`auth.register.roles.${role}Help`)}
                  </span>
                </span>
              </label>
            ))}
          </div>
          <p id="register-role-help" className="text-muted-foreground text-sm">
            {t("auth.register.roleHelp")}
          </p>
          {errors.role?.message && (
            <p aria-live="polite" className="text-destructive text-sm">
              {t(errors.role.message)}
            </p>
          )}
        </fieldset>
        {options.google && (
          <>
            <GoogleSignInButton intent="sign_up" role={chosenRole} />
            <OrDivider />
          </>
        )}
        <FormField
          id="register-email"
          label={t("auth.email")}
          required
          helper={t("auth.emailHelp")}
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
          id="register-password"
          label={t("auth.password.label")}
          required
          helper={t("auth.password.help", ruleParams)}
          error={
            passwordErrors.length > 0 ? (
              <span className="flex flex-col">
                {passwordErrors.map((key) => (
                  <span key={key}>{t(key, ruleParams)}</span>
                ))}
              </span>
            ) : undefined
          }
        >
          {(control) => (
            <Input
              {...control}
              type="password"
              autoComplete="new-password"
              className="h-9"
              {...register("password")}
            />
          )}
        </FormField>
        <FormError
          message={formError ? t(formError) : undefined}
          action={
            formError === "auth.errors.generic" ? (
              <Button
                type="button"
                variant="outline"
                onClick={() => void onSubmit()}
              >
                {t("common.retry")}
              </Button>
            ) : undefined
          }
        />
        <SubmitButton
          pending={mutation.isPending}
          pendingLabel={t("auth.register.submitting")}
          variant="brand"
        >
          {t("auth.register.submit")}
        </SubmitButton>
      </form>
    </AuthCard>
  );
}

export default RegisterPage;
