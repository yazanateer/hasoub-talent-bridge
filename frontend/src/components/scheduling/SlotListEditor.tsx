import { useFieldArray, useFormContext } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { inputClass } from "@/components/scheduling/styles";
import { Button } from "@/components/ui/button";
import { emptySlot, type SlotFormValue } from "@/lib/scheduling/schemas";

interface SlotsForm {
  slots: SlotFormValue[];
}

interface SlotListEditorProps {
  /** Prefix for element ids, unique per form on the page. */
  idPrefix: string;
  disabled?: boolean;
}

/**
 * Editable list of slots inside a react-hook-form FormProvider whose values
 * have a `slots` array. Starts are entered in the viewer's local time.
 */
export function SlotListEditor({ idPrefix, disabled }: SlotListEditorProps) {
  const { t } = useTranslation();
  const {
    control,
    register,
    formState: { errors },
  } = useFormContext<SlotsForm>();
  const { fields, append, remove } = useFieldArray({ control, name: "slots" });
  const countError = errors.slots?.root?.message ?? errors.slots?.message;

  return (
    <fieldset className="flex flex-col gap-3" disabled={disabled}>
      {fields.map((field, index) => {
        const slotErrors = errors.slots?.[index];
        const startId = `${idPrefix}-slot-${index}-start`;
        const durationId = `${idPrefix}-slot-${index}-duration`;
        return (
          <div
            key={field.id}
            className="flex flex-wrap items-end gap-3 rounded-lg border p-3"
          >
            <span className="w-full text-sm font-medium">
              {t("scheduling.slot.number", { n: index + 1 })}
            </span>
            <div className="flex min-w-48 flex-1 flex-col gap-1.5">
              <label htmlFor={startId} className="text-sm">
                {t("scheduling.slot.start")}
              </label>
              <input
                id={startId}
                type="datetime-local"
                className={inputClass}
                aria-invalid={slotErrors?.start ? true : undefined}
                {...register(`slots.${index}.start`)}
              />
              {slotErrors?.start?.message && (
                <p className="text-destructive text-sm">
                  {t(slotErrors.start.message)}
                </p>
              )}
            </div>
            <div className="flex w-36 flex-col gap-1.5">
              <label htmlFor={durationId} className="text-sm">
                {t("scheduling.slot.duration")}
              </label>
              <input
                id={durationId}
                type="number"
                min={15}
                max={120}
                step={5}
                className={inputClass}
                aria-invalid={slotErrors?.duration_minutes ? true : undefined}
                {...register(`slots.${index}.duration_minutes`, {
                  valueAsNumber: true,
                })}
              />
              {slotErrors?.duration_minutes?.message && (
                <p className="text-destructive text-sm">
                  {t(slotErrors.duration_minutes.message)}
                </p>
              )}
            </div>
            <Button type="button" variant="ghost" onClick={() => remove(index)}>
              {t("scheduling.slot.remove")}
            </Button>
          </div>
        );
      })}
      {countError && (
        <p role="alert" className="text-destructive text-sm">
          {t(countError)}
        </p>
      )}
      <div>
        <Button
          type="button"
          variant="outline"
          onClick={() => append(emptySlot())}
        >
          {t("scheduling.slot.add")}
        </Button>
      </div>
    </fieldset>
  );
}

export default SlotListEditor;
