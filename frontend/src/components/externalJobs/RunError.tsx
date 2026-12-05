import { useTranslation } from "react-i18next";

/**
 * A failed or suspicious Source_Run's error category and message (23.5). Both
 * come from job-service's fixed vocabulary, so they are shown in the user's
 * language; the stored English sentence is the fallback for a new category.
 */
export function RunError({
  category,
  message,
}: {
  category: string | null;
  message: string | null;
}) {
  const { t } = useTranslation();
  if (!category && !message) return null;
  const key = category ?? "failed";
  return (
    <p className="text-sm" data-testid="run-error">
      <span className="font-medium">
        {t(`externalJobs.runError.${key}.label`, { defaultValue: key })}
      </span>
      {": "}
      {t(`externalJobs.runError.${key}.message`, {
        defaultValue: message ?? "",
      })}
    </p>
  );
}
