import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";

const MAX_MESSAGE = 2000;

interface DeclineFormProps {
  id: string;
  pending: boolean;
  onSubmit: (message: string) => void;
  onCancel: () => void;
}

/** A decline needs a message the referrer will see: 1 to 2000 characters (4.5, 4.6). */
export function DeclineForm({
  id,
  pending,
  onSubmit,
  onCancel,
}: DeclineFormProps) {
  const { t } = useTranslation();
  const [message, setMessage] = useState("");
  const [invalid, setInvalid] = useState(false);
  const fieldId = `${id}-decline-message`;

  return (
    <form
      noValidate
      className="flex flex-col gap-2"
      onSubmit={(event) => {
        event.preventDefault();
        const trimmed = message.trim();
        if (trimmed.length < 1 || trimmed.length > MAX_MESSAGE) {
          setInvalid(true);
          return;
        }
        setInvalid(false);
        onSubmit(trimmed);
      }}
    >
      <label htmlFor={fieldId} className="text-sm font-medium">
        {t("referrer.queue.declineMessage")}
      </label>
      <textarea
        id={fieldId}
        dir="auto"
        rows={3}
        value={message}
        aria-invalid={invalid ? true : undefined}
        aria-describedby={invalid ? `${fieldId}-error` : undefined}
        onChange={(event) => setMessage(event.target.value)}
        className="border-input bg-background focus-visible:ring-ring/50 aria-invalid:border-destructive w-full rounded-lg border px-3 py-2 text-start outline-none focus-visible:ring-3"
      />
      {invalid && (
        <p id={`${fieldId}-error`} className="text-destructive text-sm">
          {t("referrer.errors.validation")}
        </p>
      )}
      <div className="flex gap-2">
        <Button type="submit" variant="destructive" disabled={pending}>
          {t("referrer.queue.confirmDecline")}
        </Button>
        <Button type="button" variant="outline" onClick={onCancel}>
          {t("jobs.actions.cancel")}
        </Button>
      </div>
    </form>
  );
}
