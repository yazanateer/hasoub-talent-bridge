import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { NoteTierBadge } from "@/components/candidateFile/NoteTierBadge";
import { Button } from "@/components/ui/button";
import {
  NOTE_TIERS,
  type NoteInput,
  type NoteTier,
} from "@/lib/candidateFile/candidateFileApi";

export const NOTE_BODY_MAX = 5000;

const noteSchema = z.object({
  tier: z.enum(NOTE_TIERS, { error: "notes.errors.tier" }),
  body: z
    .string()
    .trim()
    .min(1, "notes.errors.body")
    .max(NOTE_BODY_MAX, "notes.errors.body"),
});

interface NoteFormProps {
  /** Unique per form instance, for label ids. */
  id: string;
  onSubmit: (note: NoteInput) => Promise<unknown>;
  pending: boolean;
  /** Editing: the tier is fixed and shown, never chosen again. */
  fixedTier?: NoteTier;
  initialBody?: string;
  onCancel?: () => void;
}

/**
 * A note body and its tier. A new note has no tier preselected, and Save stays
 * disabled until a tier is chosen and the trimmed body is 1 to 5000 characters.
 */
export function NoteForm({
  id,
  onSubmit,
  pending,
  fixedTier,
  initialBody = "",
  onCancel,
}: NoteFormProps) {
  const { t } = useTranslation();
  const {
    register,
    handleSubmit,
    reset,
    watch,
    formState: { errors, isValid },
  } = useForm<NoteInput>({
    resolver: zodResolver(noteSchema),
    mode: "onChange",
    defaultValues: { tier: fixedTier, body: initialBody },
  });
  const length = watch("body")?.trim().length ?? 0;

  const submit = handleSubmit(async (values) => {
    try {
      await onSubmit(values);
      if (!fixedTier) reset({ tier: undefined, body: "" });
    } catch {
      // The caller shows the localized rejection reason.
    }
  });

  return (
    <form noValidate onSubmit={submit} className="flex flex-col gap-3">
      {fixedTier ? (
        <NoteTierBadge tier={fixedTier} />
      ) : (
        <fieldset className="flex flex-col gap-1">
          <legend className="font-medium">{t("notes.tierLegend")}</legend>
          {NOTE_TIERS.map((tier) => (
            <div key={tier} className="flex items-start gap-2">
              <input
                id={`${id}-tier-${tier}`}
                type="radio"
                value={tier}
                aria-describedby={`${id}-tier-${tier}-help`}
                className="mt-1"
                {...register("tier")}
              />
              <div className="flex flex-col">
                <label htmlFor={`${id}-tier-${tier}`}>
                  {t(`notes.tier.${tier}`)}
                </label>
                <span
                  id={`${id}-tier-${tier}-help`}
                  className="text-muted-foreground text-sm"
                >
                  {t(`notes.tierHelp.${tier}`)}
                </span>
              </div>
            </div>
          ))}
        </fieldset>
      )}
      <label htmlFor={`${id}-body`} className="font-medium">
        {t("notes.body")}
      </label>
      <textarea
        id={`${id}-body`}
        rows={4}
        dir="auto"
        aria-invalid={errors.body ? true : undefined}
        className="border-input bg-background focus-visible:ring-ring/50 aria-invalid:border-destructive w-full rounded-lg border px-3 py-2 text-start outline-none focus-visible:ring-3"
        {...register("body")}
      />
      <p className="text-muted-foreground text-sm">
        {t("notes.count", { count: length })}
      </p>
      {errors.body?.message && (
        <p className="text-destructive text-sm">{t(errors.body.message)}</p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={!isValid || pending}>
          {pending
            ? t("notes.saving")
            : fixedTier
              ? t("notes.saveEdit")
              : t("notes.save")}
        </Button>
        {onCancel && (
          <Button type="button" variant="outline" onClick={onCancel}>
            {t("notes.cancel")}
          </Button>
        )}
      </div>
    </form>
  );
}
