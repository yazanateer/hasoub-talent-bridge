import { zodResolver } from "@hookform/resolvers/zod";
import { useForm, useWatch } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import {
  type ExtractedField,
  type StructuredExtraction,
  cvErrorMessage,
} from "@/lib/cv/cvApi";
import { useConfirmCv, useSubmitCvCorrections } from "@/lib/cv/useCv";
import { useCvFieldLabel } from "@/lib/cv/useCvFieldLabel";

const inputClass =
  "h-9 w-full rounded-lg border border-input bg-background px-3 text-start outline-none focus-visible:ring-3 focus-visible:ring-ring/50 aria-invalid:border-destructive";

const schema = z.object({
  values: z.record(z.string(), z.string().max(2000, "cv.errors.valueTooLong")),
  acknowledged: z.boolean(),
});
type ReviewForm = z.infer<typeof schema>;

// Values typed in Latin script regardless of the UI direction.
const LTR_FIELDS = new Set(["email", "phone", "profile_url"]);

function confidenceLevel(confidence: number): "high" | "medium" | "low" {
  if (confidence >= 0.8) return "high";
  if (confidence >= 0.5) return "medium";
  return "low";
}

function initialValues(fields: ExtractedField[]): Record<string, string> {
  return Object.fromEntries(
    fields.map((f) => [f.name, f.corrected_value ?? f.value]),
  );
}

/** Only values that differ from what was extracted are sent as corrections. */
function changed(
  fields: ExtractedField[],
  values: Record<string, string>,
): Record<string, string> {
  return Object.fromEntries(
    fields
      .filter((f) => (values[f.name] ?? f.value) !== f.value)
      .map((f) => [f.name, values[f.name] ?? f.value]),
  );
}

/** Review, correct and explicitly confirm a Parsed CV version (Requirement 7). */
export function CvReviewForm({
  extraction,
}: {
  extraction: StructuredExtraction;
}) {
  const { t } = useTranslation();
  const label = useCvFieldLabel();
  const { fields, version_id: versionId } = extraction;
  const saveCorrections = useSubmitCvCorrections(versionId);
  const confirm = useConfirmCv(versionId);
  const {
    register,
    handleSubmit,
    setError,
    control,
    formState: { errors, isSubmitting },
  } = useForm<ReviewForm>({
    resolver: zodResolver(schema),
    defaultValues: { values: initialValues(fields), acknowledged: false },
  });

  const acknowledged = useWatch({ control, name: "acknowledged" });

  const fail = (error: unknown) => {
    const { key, values } = cvErrorMessage(error);
    setError("root", { message: t(key, values) });
  };

  const onSave = handleSubmit(async ({ values }) => {
    try {
      await saveCorrections.mutateAsync(changed(fields, values));
    } catch (error) {
      fail(error);
    }
  });

  const onConfirm = handleSubmit(async ({ values }) => {
    try {
      await confirm.mutateAsync(changed(fields, values));
    } catch (error) {
      fail(error);
    }
  });

  if (fields.length === 0) {
    return <p className="text-muted-foreground">{t("cv.review.empty")}</p>;
  }

  return (
    <form noValidate onSubmit={onConfirm} className="flex flex-col gap-4">
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold">{t("cv.review.title")}</h2>
        <p className="text-muted-foreground text-sm">{t("cv.review.intro")}</p>
      </div>
      {fields.map((field) => {
        const id = `cv-field-${field.name}`;
        const level = confidenceLevel(field.confidence);
        return (
          <div
            key={field.name}
            className="flex flex-col gap-1.5 rounded-lg border p-3"
            data-testid="cv-field"
          >
            <label htmlFor={id} className="text-sm font-medium">
              {label(field.name)}
            </label>
            <input
              id={id}
              dir={LTR_FIELDS.has(field.name) ? "ltr" : "auto"}
              className={inputClass}
              {...register(`values.${field.name}`)}
            />
            <p className="text-muted-foreground text-xs">
              {t("cv.review.confidence", {
                level: t(`cv.review.confidenceLevel.${level}`),
                percent: Math.round(field.confidence * 100),
              })}
            </p>
            <p className="text-muted-foreground text-xs">
              {t("cv.review.source")}{" "}
              <q dir="auto" className="text-foreground">
                {field.provenance.text}
              </q>
            </p>
          </div>
        );
      })}
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1" {...register("acknowledged")} />
        <span>{t("cv.review.acknowledge")}</span>
      </label>
      {errors.root?.message && (
        <p role="alert" className="text-destructive text-sm">
          {errors.root.message}
        </p>
      )}
      {saveCorrections.isSuccess && !isSubmitting && (
        <p role="status" className="text-sm">
          {t("cv.review.saved")}
        </p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          variant="outline"
          disabled={isSubmitting}
          onClick={() => void onSave()}
        >
          {t("cv.review.saveCorrections")}
        </Button>
        <Button type="submit" disabled={isSubmitting || !acknowledged}>
          {isSubmitting ? t("cv.review.confirming") : t("cv.review.confirm")}
        </Button>
      </div>
    </form>
  );
}
