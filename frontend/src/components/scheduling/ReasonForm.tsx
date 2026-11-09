import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { textareaClass } from "@/components/scheduling/styles";
import { Button } from "@/components/ui/button";
import { schedulingErrorKey } from "@/lib/scheduling/errors";
import { type ReasonFormValue, reasonSchema } from "@/lib/scheduling/schemas";

interface ReasonFormProps {
  id: string;
  /** i18n keys for the heading and the submit button. */
  titleKey: string;
  submitKey: string;
  destructive?: boolean;
  onSubmit: (reason: string | null) => Promise<unknown>;
  error: unknown;
  busy: boolean;
}

/** An action with an optional reason of up to 500 characters (cancel, reschedule). */
export function ReasonForm({
  id,
  titleKey,
  submitKey,
  destructive,
  onSubmit,
  error,
  busy,
}: ReasonFormProps) {
  const { t } = useTranslation();
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<ReasonFormValue>({
    resolver: zodResolver(reasonSchema),
    defaultValues: { reason: "" },
  });

  const submit = handleSubmit(async (values) => {
    await onSubmit(values.reason ? values.reason : null).catch(() => undefined);
  });

  return (
    <form
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-2 rounded-lg border p-4"
    >
      <h3 className="font-semibold">{t(titleKey)}</h3>
      <label htmlFor={id} className="text-sm">
        {t("scheduling.meeting.reason")}
      </label>
      <textarea
        id={id}
        rows={3}
        disabled={busy}
        className={textareaClass}
        aria-invalid={errors.reason ? true : undefined}
        {...register("reason")}
      />
      {errors.reason?.message && (
        <p className="text-destructive text-sm">{t(errors.reason.message)}</p>
      )}
      {error ? (
        <p role="alert" className="text-destructive text-sm">
          {t(schedulingErrorKey(error))}
        </p>
      ) : null}
      <div>
        <Button
          type="submit"
          variant={destructive ? "destructive" : "default"}
          disabled={busy}
        >
          {t(submitKey)}
        </Button>
      </div>
    </form>
  );
}

export default ReasonForm;
