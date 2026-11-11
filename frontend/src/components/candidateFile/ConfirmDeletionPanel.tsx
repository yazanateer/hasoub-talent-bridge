import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { z } from "zod";

import { Button } from "@/components/ui/button";

const confirmSchema = z.object({
  understood: z.boolean().refine((value) => value),
});
type ConfirmForm = z.infer<typeof confirmSchema>;

interface ConfirmDeletionPanelProps {
  onConfirm: () => Promise<unknown>;
  onBack: () => void;
  pending: boolean;
}

/**
 * The explicit confirmation step before a deletion request is sent: it states
 * what the request asks of HasoubLabs, and nothing is sent until the Candidate
 * ticks the box and confirms (Requirement 17.3).
 */
export function ConfirmDeletionPanel({
  onConfirm,
  onBack,
  pending,
}: ConfirmDeletionPanelProps) {
  const { t } = useTranslation();
  const {
    register,
    handleSubmit,
    formState: { isValid },
  } = useForm<ConfirmForm>({
    resolver: zodResolver(confirmSchema),
    mode: "onChange",
    defaultValues: { understood: false },
  });

  return (
    <form
      noValidate
      role="region"
      aria-labelledby="confirm-deletion-title"
      onSubmit={handleSubmit(() => onConfirm().catch(() => undefined))}
      className="border-destructive/40 flex flex-col gap-3 rounded-lg border p-4"
    >
      <h3 id="confirm-deletion-title" className="font-semibold">
        {t("deletion.self.confirmTitle")}
      </h3>
      <p>{t("deletion.self.confirmBody")}</p>
      <label className="flex items-start gap-2">
        <input type="checkbox" className="mt-1" {...register("understood")} />
        <span>{t("deletion.self.confirmCheck")}</span>
      </label>
      <div className="flex flex-wrap gap-2">
        <Button
          type="submit"
          variant="destructive"
          disabled={!isValid || pending}
        >
          {pending ? t("deletion.self.sending") : t("deletion.self.confirm")}
        </Button>
        <Button type="button" variant="outline" onClick={onBack}>
          {t("deletion.self.back")}
        </Button>
      </div>
    </form>
  );
}
