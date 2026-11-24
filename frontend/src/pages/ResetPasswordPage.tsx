import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";
import { z } from "zod";

import { AuthLink } from "@/components/auth/AuthLink";
import { fieldMessages } from "@/components/auth/fieldMessages";
import { AuthCard } from "@/components/layout/AuthCard";
import {
  FormError,
  FormField,
  SubmitButton,
} from "@/components/patterns/FormField";
import { Input } from "@/components/ui/input";
import { classifyAuthError, confirmPasswordReset } from "@/lib/auth/authApi";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { FORGOT_PASSWORD_PATH } from "@/lib/auth/paths";
import {
  PASSWORD_MAX_LENGTH,
  PASSWORD_MIN_LENGTH,
  passwordSchema,
} from "@/lib/auth/passwordPolicy";

const schema = z
  .object({ password: passwordSchema, confirm: z.string() })
  .refine((values) => values.password === values.confirm, {
    path: ["confirm"],
    message: "auth.password.mismatch",
  });
type Values = z.infer<typeof schema>;

type View = "form" | "success" | "invalid";

/**
 * Opens `/reset-password?token=…` (requirements 3.5-3.12). Nothing is sent
 * until the user submits; a missing or rejected token shows the same message.
 */
export function ResetPasswordPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const token = params.get("token")?.trim() ?? "";
  const [view, setView] = useState<View>(token ? "form" : "invalid");
  const [retryable, setRetryable] = useState(false);
  const mutation = useMutation({
    mutationFn: (password: string) => confirmPasswordReset(token, password),
  });
  const {
    register,
    handleSubmit,
    setError,
    reset,
    formState: { errors },
  } = useForm<Values>({
    resolver: zodResolver(schema),
    criteriaMode: "all",
  });

  const onSubmit = handleSubmit(async (values) => {
    if (mutation.isPending) return;
    setRetryable(false);
    try {
      await mutation.mutateAsync(values.password);
      reset({ password: "", confirm: "" });
      setView("success");
    } catch (error) {
      const failure = classifyAuthError(error);
      if (failure.kind === "invalid_token") setView("invalid");
      else if (failure.kind === "validation")
        setError(
          "password",
          { message: "auth.password.rules.minLength" },
          { shouldFocus: true },
        );
      else setRetryable(true);
    }
  });

  const ruleParams = { min: PASSWORD_MIN_LENGTH, max: PASSWORD_MAX_LENGTH };
  const passwordErrors = fieldMessages(errors.password);

  if (view === "invalid") {
    return (
      <AuthCard title={t("auth.reset.title")}>
        <p role="alert" data-testid="reset-invalid">
          {t("auth.reset.invalid")}
        </p>
        <AuthLink to={FORGOT_PASSWORD_PATH}>
          {t("auth.reset.requestNew")}
        </AuthLink>
      </AuthCard>
    );
  }

  if (view === "success") {
    return (
      <AuthCard title={t("auth.reset.title")}>
        <p role="status" data-testid="reset-success">
          {t("auth.reset.success")}
        </p>
        <AuthLink to={SIGN_IN_PATH}>{t("auth.links.signIn")}</AuthLink>
      </AuthCard>
    );
  }

  return (
    <AuthCard
      title={t("auth.reset.title")}
      footer={<AuthLink to={SIGN_IN_PATH}>{t("auth.links.signIn")}</AuthLink>}
    >
      <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
        <FormField
          id="reset-password"
          label={t("auth.password.newLabel")}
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
        <FormField
          id="reset-confirm"
          label={t("auth.password.confirmLabel")}
          required
          helper={t("auth.password.confirmHelp")}
          error={errors.confirm?.message && t(errors.confirm.message)}
        >
          {(control) => (
            <Input
              {...control}
              type="password"
              autoComplete="new-password"
              className="h-9"
              {...register("confirm")}
            />
          )}
        </FormField>
        <FormError message={retryable ? t("auth.errors.generic") : undefined} />
        <SubmitButton
          pending={mutation.isPending}
          pendingLabel={t("auth.reset.submitting")}
          variant="brand"
        >
          {t("auth.reset.submit")}
        </SubmitButton>
      </form>
    </AuthCard>
  );
}

export default ResetPasswordPage;
