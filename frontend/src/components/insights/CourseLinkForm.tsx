import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";

import {
  FormError,
  FormField,
  SubmitButton,
} from "@/components/patterns/FormField";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { courseLinkErrorMessage } from "@/lib/insights/errors";
import {
  type CourseLinkCreateValues,
  courseLinkCreateSchema,
} from "@/lib/insights/schemas";

export interface SkillOption {
  skill: string;
  label: string;
}

interface CourseLinkFormProps {
  /** Unique per form on the page, for field ids. */
  id: string;
  /** `create` asks for the skill; `edit` keeps the link's skill. */
  mode: "create" | "edit";
  defaultValues?: CourseLinkCreateValues;
  /** Skills to suggest while typing; any skill may still be entered. */
  skillOptions?: readonly SkillOption[];
  /** Saves the values; a rejected promise carries the server's refusal. */
  onSubmit: (values: CourseLinkCreateValues) => Promise<unknown>;
  onCancel?: () => void;
}

const EMPTY: CourseLinkCreateValues = { skill: "", title: "", url: "" };

/**
 * Create or change a Course_Link (skill-gap-insights 5.1, 5.2). The form checks
 * what it can before sending; the server's refusal is shown next to the field
 * it concerns (an address with its reason, an unknown skill, the title) or for
 * the whole form (a full skill, a removed link), and the entered text stays.
 */
export function CourseLinkForm({
  id,
  mode,
  defaultValues = EMPTY,
  skillOptions = [],
  onSubmit,
  onCancel,
}: CourseLinkFormProps) {
  const { t } = useTranslation();
  const [formError, setFormError] = useState<string | null>(null);
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<CourseLinkCreateValues>({
    resolver: zodResolver(courseLinkCreateSchema),
    defaultValues,
  });

  const submit = handleSubmit(async (values) => {
    setFormError(null);
    try {
      await onSubmit(values);
      if (mode === "create") reset(EMPTY);
    } catch (error) {
      const message = courseLinkErrorMessage(error);
      if (message.field && (mode === "create" || message.field !== "skill")) {
        setError(
          message.field,
          { message: message.key },
          { shouldFocus: true },
        );
      } else {
        setFormError(t(message.key, message.values));
      }
    }
  });

  // Field messages, from the schema or the server, are i18n keys.
  const errorText = (message: string | undefined) =>
    message ? t(message) : undefined;
  const listId = `${id}-skills`;

  return (
    <form
      noValidate
      onSubmit={submit}
      data-testid={`course-link-form-${mode}`}
      className="flex min-w-0 flex-col gap-4"
    >
      <div className="wide:grid-cols-2 grid gap-4">
        {mode === "create" && (
          <FormField
            id={`${id}-skill`}
            label={t("insights.courseLinks.skill")}
            required
            error={errorText(errors.skill?.message)}
          >
            {(control) => (
              <>
                <Input
                  {...control}
                  dir="auto"
                  list={listId}
                  autoComplete="off"
                  className="h-9"
                  {...register("skill")}
                />
                <datalist id={listId}>
                  {skillOptions.map((option) => (
                    <option key={option.skill} value={option.skill}>
                      {option.label}
                    </option>
                  ))}
                </datalist>
              </>
            )}
          </FormField>
        )}
        <FormField
          id={`${id}-title`}
          label={t("insights.courseLinks.linkTitle")}
          required
          error={errorText(errors.title?.message)}
        >
          {(control) => (
            <Input
              {...control}
              dir="auto"
              maxLength={200}
              className="h-9"
              {...register("title")}
            />
          )}
        </FormField>
        <FormField
          id={`${id}-url`}
          label={t("insights.courseLinks.url")}
          required
          helper={t("insights.courseLinks.urlHint")}
          error={errorText(errors.url?.message)}
          className="wide:col-span-2"
        >
          {(control) => (
            <Input
              {...control}
              type="url"
              dir="ltr"
              inputMode="url"
              className="h-9"
              {...register("url")}
            />
          )}
        </FormField>
      </div>
      <FormError
        message={formError ?? undefined}
        testId="course-link-form-error"
      />
      <div className="flex flex-wrap gap-2">
        <SubmitButton
          pending={isSubmitting}
          pendingLabel={t("insights.courseLinks.saving")}
        >
          {mode === "create"
            ? t("insights.courseLinks.add")
            : t("insights.courseLinks.save")}
        </SubmitButton>
        {onCancel && (
          <Button type="button" variant="outline" size="lg" onClick={onCancel}>
            {t("insights.courseLinks.cancel")}
          </Button>
        )}
      </div>
    </form>
  );
}
