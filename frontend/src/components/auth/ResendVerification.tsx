import { useMutation } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import { FormError } from "@/components/patterns/FormField";
import { Button } from "@/components/ui/button";
import { resendVerification } from "@/lib/auth/authApi";

/**
 * Requests a new verification email for a known address. Disabled while the
 * request is in flight, so one activation sends one request (1.9, 1.10); the
 * acknowledgement is identical whether or not the address is registered.
 */
export function ResendVerification({ email }: { email: string }) {
  const { t } = useTranslation();
  const resend = useMutation({ mutationFn: () => resendVerification(email) });
  return (
    <div className="flex flex-col items-start gap-2">
      <Button
        type="button"
        variant="outline"
        size="lg"
        disabled={resend.isPending}
        onClick={() => resend.mutate()}
      >
        {resend.isPending ? t("auth.resend.sending") : t("auth.resend.action")}
      </Button>
      {resend.isSuccess && (
        <p role="status" className="text-sm">
          {t("auth.resend.done")}
        </p>
      )}
      {resend.isError && <FormError message={t("auth.errors.generic")} />}
    </div>
  );
}
