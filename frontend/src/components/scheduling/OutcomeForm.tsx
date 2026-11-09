import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { textareaClass } from "@/components/scheduling/styles";
import { Button } from "@/components/ui/button";
import { schedulingErrorKey } from "@/lib/scheduling/errors";
import type { OutcomeInput } from "@/lib/scheduling/schedulingApi";
import { type OutcomeFormValue, outcomeSchema } from "@/lib/scheduling/schemas";

interface OutcomeFormProps {
  onSubmit: (body: OutcomeInput) => Promise<unknown>;
  error: unknown;
  busy: boolean;
}

/** HL_Admin records the Meeting_Outcome: decision, internal write-up, decline message. */
export function OutcomeForm({ onSubmit, error, busy }: OutcomeFormProps) {
  const { t } = useTranslation();
  const {
    register,
    handleSubmit,
    control,
    formState: { errors },
  } = useForm<OutcomeFormValue>({
    resolver: zodResolver(outcomeSchema),
    defaultValues: { decision: "approve", write_up: "", decline_message: "" },
  });
  const decision = useWatch({ control, name: "decision" });

  const submit = handleSubmit(async (values) => {
    await onSubmit({
      decision: values.decision,
      write_up: values.write_up,
      decline_message:
        values.decision === "decline" ? values.decline_message : null,
    }).catch(() => undefined);
  });

  return (
    <form
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-lg border p-4"
    >
      <h3 className="font-semibold">{t("scheduling.admin.outcomeTitle")}</h3>
      <fieldset className="flex flex-col gap-3" disabled={busy}>
        <legend className="mb-1 text-sm font-medium">
          {t("scheduling.outcome.decision")}
        </legend>
        <div className="flex flex-wrap gap-4">
          {(["approve", "decline"] as const).map((value) => (
            <label key={value} className="flex items-center gap-2">
              <input type="radio" value={value} {...register("decision")} />
              {t(`scheduling.outcome.${value}`)}
            </label>
          ))}
        </div>
        <label htmlFor="outcome-write-up" className="text-sm font-medium">
          {t("scheduling.outcome.writeUp")}
        </label>
        <p className="text-muted-foreground text-xs">
          {t("scheduling.outcome.writeUpHint")}
        </p>
        <textarea
          id="outcome-write-up"
          rows={6}
          className={textareaClass}
          aria-invalid={errors.write_up ? true : undefined}
          {...register("write_up")}
        />
        {errors.write_up?.message && (
          <p className="text-destructive text-sm">
            {t(errors.write_up.message)}
          </p>
        )}
        {decision === "decline" && (
          <>
            <label
              htmlFor="outcome-decline-message"
              className="text-sm font-medium"
            >
              {t("scheduling.outcome.declineMessage")}
            </label>
            <p className="text-muted-foreground text-xs">
              {t("scheduling.outcome.declineMessageHint")}
            </p>
            <textarea
              id="outcome-decline-message"
              rows={4}
              className={textareaClass}
              aria-invalid={errors.decline_message ? true : undefined}
              {...register("decline_message")}
            />
            {errors.decline_message?.message && (
              <p className="text-destructive text-sm">
                {t(errors.decline_message.message)}
              </p>
            )}
          </>
        )}
      </fieldset>
      {error ? (
        <p role="alert" className="text-destructive text-sm">
          {t(schedulingErrorKey(error))}
        </p>
      ) : null}
      <div>
        <Button type="submit" disabled={busy}>
          {t("scheduling.outcome.submit")}
        </Button>
      </div>
    </form>
  );
}

export default OutcomeForm;
