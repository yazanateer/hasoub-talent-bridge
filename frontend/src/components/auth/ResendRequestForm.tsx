import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation } from "@tanstack/react-query";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import {
  FormError,
  FormField,
  SubmitButton,
} from "@/components/patterns/FormField";
import { Input } from "@/components/ui/input";
import { resendVerification } from "@/lib/auth/authApi";
import { emailSchema } from "@/lib/auth/passwordPolicy";

const schema = z.object({ email: emailSchema });
type Values = z.infer<typeof schema>;

/**
 * Asks for an address and requests a new verification email (2.3, 2.6, 2.7).
 * The acknowledgement never reveals whether the address is registered.
 */
export function ResendRequestForm() {
  const { t } = useTranslation();
  const resend = useMutation({
    mutationFn: (email: string) => resendVerification(email),
  });
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<Values>({ resolver: zodResolver(schema) });

  if (resend.isSuccess) {
    return (
      <p role="status" className="text-sm">
        {t("auth.resend.done")}
      </p>
    );
  }

  return (
    <form
      noValidate
      className="flex flex-col gap-4"
      onSubmit={handleSubmit((values) => {
        if (!resend.isPending) resend.mutate(values.email);
      })}
    >
      <FormField
        id="resend-email"
        label={t("auth.email")}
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
      <FormError
        message={resend.isError ? t("auth.errors.generic") : undefined}
      />
      <SubmitButton
        pending={resend.isPending}
        pendingLabel={t("auth.resend.sending")}
      >
        {t("auth.resend.submit")}
      </SubmitButton>
    </form>
  );
}
