import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { AuthLink } from "@/components/auth/AuthLink";
import { AuthCard } from "@/components/layout/AuthCard";
import {
  FormError,
  FormField,
  SubmitButton,
} from "@/components/patterns/FormField";
import { Input } from "@/components/ui/input";
import { requestPasswordReset } from "@/lib/auth/authApi";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { emailSchema } from "@/lib/auth/passwordPolicy";

const schema = z.object({ email: emailSchema });
type Values = z.infer<typeof schema>;

/**
 * Password-reset request (requirements 3.1-3.4). The acknowledgement has the
 * same text whether or not the address is registered.
 */
export function ForgotPasswordPage() {
  const { t } = useTranslation();
  const mutation = useMutation({
    mutationFn: (email: string) => requestPasswordReset(email),
  });
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<Values>({ resolver: zodResolver(schema) });

  const onSubmit = handleSubmit((values) => {
    if (!mutation.isPending) mutation.mutate(values.email.trim());
  });

  return (
    <AuthCard
      title={t("auth.forgot.title")}
      description={
        mutation.isSuccess ? undefined : t("auth.forgot.description")
      }
      footer={<AuthLink to={SIGN_IN_PATH}>{t("auth.links.signIn")}</AuthLink>}
    >
      {mutation.isSuccess ? (
        <p role="status" data-testid="forgot-done">
          {t("auth.forgot.done")}
        </p>
      ) : (
        <form noValidate onSubmit={onSubmit} className="flex flex-col gap-4">
          <FormField
            id="forgot-email"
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
          <FormError
            message={mutation.isError ? t("auth.errors.generic") : undefined}
          />
          <SubmitButton
            pending={mutation.isPending}
            pendingLabel={t("auth.forgot.submitting")}
            variant="brand"
          >
            {t("auth.forgot.submit")}
          </SubmitButton>
        </form>
      )}
    </AuthCard>
  );
}

export default ForgotPasswordPage;
