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
import { BODY_MAX_LENGTH } from "@/lib/threads/config";
import { usePostKey } from "@/lib/threads/postKey";
import { INPUT_CLASS } from "@/lib/threads/styles";
import type { PostMessageInput } from "@/lib/threads/schemas";

const replySchema = z.object({
  body: z
    .string()
    .trim()
    .min(1, "threads.form.bodyRequired")
    .max(BODY_MAX_LENGTH, "threads.form.bodyTooLong"),
});
type ReplyValues = z.infer<typeof replySchema>;

interface ThreadReplyFormProps {
  id: string;
  onSubmit: (input: PostMessageInput) => Promise<unknown>;
  candidateNotice?: boolean;
  error?: ReactNode;
  /** Send stays disabled, e.g. once the Thread is no longer available (22.9). */
  disabled?: boolean;
}

/**
 * A reply, validated after trimming before any request (threads 21.3). Send is
 * disabled in flight (21.4); on success the field clears (21.11); on failure the
 * text stays and an unchanged resend reuses the failed attempt's Post_Key.
 */
export function ThreadReplyForm({
  id,
  onSubmit,
  candidateNotice = false,
  error,
  disabled = false,
}: ThreadReplyFormProps) {
  const { t } = useTranslation();
  const postKey = usePostKey();
  const [inFlight, setInFlight] = useState(false);
  const {
    register,
    handleSubmit,
    reset,
    formState: { errors },
  } = useForm<ReplyValues>({
    resolver: zodResolver(replySchema),
    defaultValues: { body: "" },
  });

  const submit = handleSubmit(async (values) => {
    if (inFlight || disabled) return;
    setInFlight(true);
    const post_key = postKey.keyFor(values.body);
    try {
      await onSubmit({ body: values.body, post_key });
      postKey.succeeded();
      reset({ body: "" });
    } catch {
      // The caller shows the localized reason; the text stays in the form.
    } finally {
      setInFlight(false);
    }
  });

  return (
    <form noValidate onSubmit={submit} className="flex min-w-0 flex-col gap-3">
      {candidateNotice && <CandidateVisibleNotice />}
      <label htmlFor={`${id}-body`} className="font-medium">
        {t("threads.form.replyTitle")}
      </label>
      <textarea
        id={`${id}-body`}
        rows={3}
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
      <div>
        <Button type="submit" disabled={inFlight || disabled}>
          {inFlight ? t("threads.form.sending") : t("threads.form.send")}
        </Button>
      </div>
    </form>
  );
}
