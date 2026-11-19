import { useTranslation } from "react-i18next";

/** Localized notice beside HL forms on a Candidate_Thread (threads 22.5). */
export function CandidateVisibleNotice() {
  const { t } = useTranslation();
  return (
    <p
      data-testid="candidate-visible-notice"
      className="bg-muted rounded-lg p-2 text-sm"
    >
      {t("threads.notice.candidateVisible")}
    </p>
  );
}

interface FieldErrorProps {
  id: string;
  message: string | undefined;
  max: number;
}

/** A field's localized validation message; ``message`` is an i18n key. */
export function FieldError({ id, message, max }: FieldErrorProps) {
  const { t } = useTranslation();
  if (!message) return null;
  return (
    <p id={id} className="text-destructive text-sm">
      {t(message, { max })}
    </p>
  );
}
