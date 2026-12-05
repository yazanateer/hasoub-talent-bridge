import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";

import { inputClass, textareaClass } from "@/components/externalJobs/styles";
import { FormError, FormField } from "@/components/patterns/FormField";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import {
  REJECTION_REASONS,
  type ReviewRejectInput,
} from "@/lib/externalJobs/externalJobsApi";
import { type RejectForm, rejectSchema } from "@/lib/externalJobs/schemas";

/**
 * Reject with a required reason code and an optional note (24.6). A failure
 * closes nothing and keeps the input; the page shows it (24.8).
 */
export function ReviewRejectDialog({
  pending,
  onReject,
}: {
  pending: boolean;
  onReject: (body: ReviewRejectInput) => Promise<boolean>;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<RejectForm>({
    resolver: zodResolver(rejectSchema),
    defaultValues: { note: "" },
  });
  const submit = handleSubmit(async ({ reason_code, note }) => {
    const done = await onReject(note ? { reason_code, note } : { reason_code });
    if (done) setOpen(false);
  });
  return (
    <AlertDialog open={open} onOpenChange={setOpen}>
      <AlertDialogTrigger
        render={
          <Button
            type="button"
            variant="outline"
            size="lg"
            className="min-h-11 w-full"
            data-testid="reject-open"
          >
            {t("externalJobs.decision.reject")}
          </Button>
        }
      />
      <AlertDialogContent className="max-w-md! p-6">
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-lg font-semibold">
              {t("externalJobs.decision.rejectTitle")}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {t("externalJobs.decision.rejectDescription")}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <FormField
            id="reject-reason"
            label={t("externalJobs.decision.reason")}
            error={errors.reason_code?.message && t(errors.reason_code.message)}
            required
          >
            {(control) => (
              <select
                {...control}
                className={inputClass}
                {...register("reason_code")}
              >
                <option value="">
                  {t("externalJobs.decision.chooseReason")}
                </option>
                {REJECTION_REASONS.map((reason) => (
                  <option key={reason} value={reason}>
                    {t(`externalJobs.reason.${reason}`)}
                  </option>
                ))}
              </select>
            )}
          </FormField>
          <FormField
            id="reject-note"
            label={t("externalJobs.decision.note")}
            error={errors.note?.message && t(errors.note.message)}
            optional
          >
            {(control) => (
              <textarea
                {...control}
                dir="auto"
                rows={3}
                className={textareaClass}
                {...register("note")}
              />
            )}
          </FormField>
          <FormError message={errors.root?.message && t(errors.root.message)} />
          <AlertDialogFooter className="bg-card -mx-6 -mb-6">
            <AlertDialogCancel className="min-h-11">
              {t("common.cancel")}
            </AlertDialogCancel>
            <Button
              type="submit"
              variant="destructive"
              className="min-h-11"
              disabled={pending}
              aria-busy={pending || undefined}
            >
              {t("externalJobs.decision.reject")}
            </Button>
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  );
}
