import type { ComponentPropsWithRef } from "react";
import { useTranslation } from "react-i18next";

type SkillListInputProps = ComponentPropsWithRef<"textarea"> & { id: string };

/**
 * One skill per line; the form parses it to a trimmed list with empty lines
 * dropped. Direction-neutral, so it works the same in RTL.
 */
export function SkillListInput({ id, ...props }: SkillListInputProps) {
  const { t } = useTranslation();
  return (
    <>
      <textarea
        id={id}
        dir="auto"
        rows={4}
        aria-describedby={`${id}-hint`}
        className="border-input bg-background focus-visible:ring-ring/50 aria-invalid:border-destructive w-full rounded-lg border px-3 py-2 text-start outline-none focus-visible:ring-3"
        {...props}
      />
      <p id={`${id}-hint`} className="text-muted-foreground text-xs">
        {t("jobs.fields.skillsHint")}
      </p>
    </>
  );
}
