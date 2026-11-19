import { zodResolver } from "@hookform/resolvers/zod";
import { type ReactNode, useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import {
  CandidateVisibleNotice,
  FieldError,
} from "@/components/threads/ThreadFormFields";
import { Button } from "@/components/ui/button";
import { BODY_MAX_LENGTH, SUBJECT_MAX_LENGTH } from "@/lib/threads/config";
import { usePostKey } from "@/lib/threads/postKey";
import { INPUT_CLASS } from "@/lib/threads/styles";
import type { StartThreadInput } from "@/lib/threads/schemas";

const startSchema = z.object({
  subject: z
    .string()
    .trim()
    .min(1, "threads.form.subjectRequired")
    .max(SUBJECT_MAX_LENGTH, "threads.form.subjectTooLong"),
  body: z
    .string()
    .trim()
    .min(1, "threads.form.bodyRequired")
    .max(BODY_MAX_LENGTH, "threads.form.bodyTooLong"),
});
type StartValues = z.infer<typeof startSchema>;

interface ThreadStartFormProps {
  /** Unique per form instance, for label ids. */
  id: string;
  onSubmit: (input: StartThreadInput) => Promise<unknown>;
  /** Shown beside the form on an HL Candidate_Thread form only (22.5). */
  candidateNotice?: boolean;
  /** A localized rejection reason from the caller, shown above the actions. */
  error?: ReactNode;
  onCancel?: () => void;
}

/**
 * Subject and first Message, validated after trimming before any request is
 * sent (threads 21.3). Send is disabled while a request is in flight (21.4); on
 * failure the text stays (21.7) and an unchanged resend reuses its Post_Key.
 */
export function ThreadStartForm({
  id,
  onSubmit,
  candidateNotice = false,
  error,
  onCancel,
}: ThreadStartFormProps) {
  const { t } = useTranslation();
  const postKey = usePostKey();
  const [inFlight, setInFlight] = useState(false);
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<StartValues>({
    resolver: zodResolver(startSchema),
    defaultValues: { subject: "", body: "" },
  });

  const submit = handleSubmit(async (values) => {
    if (inFlight) return;
    setInFlight(true);
    const post_key = postKey.keyFor(`${values.subject}\u0000${values.body}`);
    try {
      await onSubmit({ ...values, post_key });
      postKey.succeeded();
      reset({ subject: "", body: "" });
    } catch {
      // The caller shows the localized reason; the text stays in the form.
    } finally {
      setInFlight(false);
    }
  });

  return (
    <form noValidate onSubmit={submit} className="flex min-w-0 flex-col gap-3">
      <h3 className="font-semibold">{t("threads.form.startTitle")}</h3>
      {candidateNotice && <CandidateVisibleNotice />}
      <label htmlFor={`${id}-subject`} className="font-medium">
        {t("threads.form.subject")}
      </label>
      <input
        id={`${id}-subject`}
        dir="auto"
        aria-invalid={errors.subject ? true : undefined}
        aria-describedby={errors.subject ? `${id}-subject-error` : undefined}
        className={INPUT_CLASS}
        {...register("subject")}
      />
      <FieldError
        id={`${id}-subject-error`}
        message={errors.subject?.message}
        max={SUBJECT_MAX_LENGTH}
      />
      <label htmlFor={`${id}-body`} className="font-medium">
        {t("threads.form.body")}
      </label>
      <textarea
        id={`${id}-body`}
        rows={4}
        dir="auto"
        aria-invalid={errors.body ? true : undefined}
        aria-describedby={errors.body ? `${id}-body-error` : undefined}
        className={INPUT_CLASS}
        {...register("body")}
      />
      <FieldError
        id={`${id}-body-error`}
        message={errors.body?.message}
        max={BODY_MAX_LENGTH}
      />
      {error}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" disabled={inFlight}>
          {inFlight ? t("threads.form.sending") : t("threads.form.send")}
        </Button>
        {onCancel && (
          <Button type="button" variant="outline" onClick={onCancel}>
            {t("threads.form.cancel")}
          </Button>
        )}
      </div>
    </form>
  );
}
