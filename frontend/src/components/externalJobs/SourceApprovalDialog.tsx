import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { useTranslation } from "react-i18next";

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
import { externalJobErrorKey } from "@/lib/externalJobs/errors";
import type { ExternalSource } from "@/lib/externalJobs/externalJobsApi";
import { type ApprovalForm, approvalSchema } from "@/lib/externalJobs/schemas";
import { textareaClass } from "@/components/externalJobs/styles";

/**
 * Approve a Source with the basis for reading it. The approve control stays
 * disabled until the basis note is filled in (23.3); the note is kept when
 * the request fails (23.8). Focus moves into the dialog and back (25.5).
 */
export function SourceApprovalDialog({
  source,
  pending,
  onApprove,
}: {
  source: ExternalSource;
  pending: boolean;
  onApprove: (note: string) => Promise<unknown>;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const {
    register,
    handleSubmit,
    control,
    setError,
    formState: { errors },
  } = useForm<ApprovalForm>({
    resolver: zodResolver(approvalSchema),
    defaultValues: { note: "" },
  });
  const note = useWatch({ control, name: "note" });
  const filled = note.trim().length > 0;
  const id = `approval-note-${source.id}`;

  const submit = handleSubmit(async ({ note }) => {
    try {
      await onApprove(note);
      setOpen(false);
    } catch (error) {
      setError("root", { message: externalJobErrorKey(error) });
    }
  });

  return (
    <AlertDialog open={open} onOpenChange={setOpen}>
      <AlertDialogTrigger
        render={
          <Button type="button" className="min-h-11">
            {t("externalJobs.sources.approve")}
          </Button>
        }
      />
      <AlertDialogContent className="max-w-md! p-6">
        <form noValidate onSubmit={submit} className="flex flex-col gap-4">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-lg font-semibold">
              {t("externalJobs.sources.approveTitle")}
            </AlertDialogTitle>
            <AlertDialogDescription>
              {t("externalJobs.sources.approveDescription", {
                source: source.source_identifier,
              })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <FormField
            id={id}
            label={t("externalJobs.sources.basisNote")}
            helper={t("externalJobs.sources.basisNoteHelp")}
            error={errors.note?.message && t(errors.note.message)}
            required
          >
            {(control) => (
              <textarea
                {...control}
                dir="auto"
                rows={4}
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
              className="min-h-11"
              disabled={!filled || pending}
              aria-busy={pending || undefined}
            >
              {t("externalJobs.sources.approve")}
            </Button>
          </AlertDialogFooter>
        </form>
      </AlertDialogContent>
    </AlertDialog>
  );
}
