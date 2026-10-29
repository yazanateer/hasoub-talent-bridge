import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { Button } from "@/components/ui/button";
import { cvErrorMessage } from "@/lib/cv/cvApi";
import { useUploadCv } from "@/lib/cv/useCv";

const ACCEPT =
  ".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document";

// Only presence is checked here; type and size are validated by the server.
const schema = z.object({
  file: z.custom<ArrayLike<File>>(
    (value) =>
      typeof value === "object" &&
      value !== null &&
      (value as ArrayLike<File>).length === 1,
    "cv.errors.noFile",
  ),
});
type UploadForm = z.infer<typeof schema>;

/** Uploads a CV (first upload or a new version) to the caller's own record. */
export function CvUploadControl({ hasCv }: { hasCv: boolean }) {
  const { t } = useTranslation();
  const upload = useUploadCv();
  const {
    register,
    handleSubmit,
    reset,
    setError,
    formState: { errors, isSubmitting },
  } = useForm<UploadForm>({ resolver: zodResolver(schema) });

  const submit = handleSubmit(async ({ file }) => {
    const chosen = file[0];
    if (!chosen) return;
    try {
      await upload.mutateAsync(chosen);
      reset();
    } catch (error) {
      const { key, values } = cvErrorMessage(error);
      setError("file", { message: t(key, values) });
    }
  });

  const error = errors.file?.message;
  return (
    <form
      noValidate
      onSubmit={submit}
      className="flex flex-col gap-3 rounded-lg border p-4"
    >
      <label htmlFor="cv-file" className="font-medium">
        {hasCv ? t("cv.upload.replace") : t("cv.upload.label")}
      </label>
      <input
        id="cv-file"
        type="file"
        accept={ACCEPT}
        aria-invalid={error ? true : undefined}
        aria-describedby="cv-file-hint"
        className="text-sm file:me-3 file:rounded-md file:border file:px-2 file:py-1"
        {...register("file")}
      />
      <p id="cv-file-hint" className="text-muted-foreground text-xs">
        {t("cv.upload.hint")}
      </p>
      {error && (
        <p role="alert" className="text-destructive text-sm">
          {error.startsWith("cv.") ? t(error) : error}
        </p>
      )}
      <Button type="submit" disabled={isSubmitting} className="self-start">
        {isSubmitting ? t("cv.upload.submitting") : t("cv.upload.submit")}
      </Button>
    </form>
  );
}
