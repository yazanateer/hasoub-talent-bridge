import { zodResolver } from "@hookform/resolvers/zod";
import { FormProvider, useForm, useWatch } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { SlotListEditor } from "@/components/scheduling/SlotListEditor";
import { inputClass } from "@/components/scheduling/styles";
import { Button } from "@/components/ui/button";
import { schedulingErrorKey } from "@/lib/scheduling/errors";
import {
  FORMAT_KINDS,
  type SlotInput,
  type SlotProposalInput,
} from "@/lib/scheduling/schedulingApi";
import {
  counterSchema,
  emptySlot,
  type ProposalFormValue,
  proposalSchema,
  toSlotInputs,
} from "@/lib/scheduling/schemas";

interface ProposalModeProps {
  mode: "proposal";
  onSubmit: (body: SlotProposalInput) => Promise<unknown>;
}

interface CounterModeProps {
  mode: "counter";
  onSubmit: (slots: SlotInput[]) => Promise<unknown>;
}

type SlotProposalFormProps = (ProposalModeProps | CounterModeProps) & {
  /** i18n keys for the heading, the hint and the submit button. */
  titleKey: string;
  hintKey: string;
  submitKey: string;
  error: unknown;
  busy: boolean;
};

/**
 * An HL_Admin Slot_Proposal (2 to 5 slots and a format) or a Candidate
 * Counter_Proposal (1 to 5 slots). An out-of-range slot count is blocked here,
 * before any request (14.8). After a failed request the entered values stay
 * and the form stays editable (14.7).
 */
export function SlotProposalForm(props: SlotProposalFormProps) {
  const { t } = useTranslation();
  const { mode, titleKey, hintKey, submitKey, error, busy } = props;
  const methods = useForm<ProposalFormValue>({
    // The counter schema ignores `format`, which only the proposal mode renders.
    resolver: zodResolver(
      mode === "proposal" ? proposalSchema : counterSchema,
    ) as never,
    defaultValues: {
      slots: mode === "proposal" ? [emptySlot(), emptySlot()] : [emptySlot()],
      format: { kind: "video", detail: "" },
    },
  });
  const {
    register,
    handleSubmit,
    control,
    formState: { errors },
  } = methods;
  const kind = useWatch({ control, name: "format.kind" });
  const idPrefix = `${mode}-form`;

  const submit = handleSubmit(async (values) => {
    const slots = toSlotInputs(values.slots);
    const request =
      props.mode === "proposal"
        ? props.onSubmit({ slots, format: values.format })
        : props.onSubmit(slots);
    // The mutation's error is rendered below; values are kept for a resubmit.
    await request.catch(() => undefined);
  });

  return (
    <FormProvider {...methods}>
      <form
        noValidate
        onSubmit={submit}
        className="flex flex-col gap-4 rounded-lg border p-4"
      >
        <h3 className="font-semibold">{t(titleKey)}</h3>
        <p className="text-muted-foreground text-sm">{t(hintKey)}</p>
        <SlotListEditor idPrefix={idPrefix} disabled={busy} />
        {mode === "proposal" && (
          <fieldset className="flex flex-col gap-3" disabled={busy}>
            <legend className="mb-1 text-sm font-medium">
              {t("scheduling.format.label")}
            </legend>
            <div className="flex flex-wrap gap-4">
              {FORMAT_KINDS.map((value) => (
                <label key={value} className="flex items-center gap-2">
                  <input
                    type="radio"
                    value={value}
                    {...register("format.kind")}
                  />
                  {t(`scheduling.format.kinds.${value}`)}
                </label>
              ))}
            </div>
            <div className="flex flex-col gap-1.5">
              <label htmlFor={`${idPrefix}-detail`} className="text-sm">
                {t(`scheduling.format.detail.${kind}`)}
              </label>
              <input
                id={`${idPrefix}-detail`}
                className={inputClass}
                dir={kind === "in_person" ? undefined : "ltr"}
                aria-invalid={errors.format?.detail ? true : undefined}
                {...register("format.detail")}
              />
              {errors.format?.detail?.message && (
                <p className="text-destructive text-sm">
                  {t(errors.format.detail.message)}
                </p>
              )}
            </div>
          </fieldset>
        )}
        {error ? (
          <p role="alert" className="text-destructive text-sm">
            {t(schedulingErrorKey(error))}
          </p>
        ) : null}
        <div>
          <Button type="submit" disabled={busy}>
            {t(submitKey)}
          </Button>
        </div>
      </form>
    </FormProvider>
  );
}

export default SlotProposalForm;
