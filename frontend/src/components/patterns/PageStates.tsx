import { CircleAlert, Inbox } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";

/**
 * Loading Page_State: announced politely without moving focus (9.8).
 */
export function LoadingState({
  label,
  testId,
}: {
  label?: string;
  testId?: string;
}) {
  const { t } = useTranslation();
  return (
    <p
      role="status"
      data-testid={testId}
      className="text-muted-foreground py-6 text-sm"
    >
      {label ?? t("common.loading")}
    </p>
  );
}

/** Empty Page_State: why nothing is shown and the next action, if any (9.9). */
export function EmptyState({
  title,
  description,
  action,
  testId,
}: {
  title: ReactNode;
  description?: ReactNode;
  action?: ReactNode;
  testId?: string;
}) {
  return (
    <div
      data-testid={testId}
      className="bg-card flex flex-col items-start gap-3 rounded-lg border border-dashed p-6"
    >
      <Inbox aria-hidden="true" className="text-muted-foreground size-5" />
      <div className="flex flex-col gap-1">
        <p className="font-medium">{title}</p>
        {description && (
          <p className="text-muted-foreground text-sm">{description}</p>
        )}
      </div>
      {action}
    </div>
  );
}

/**
 * Error Page_State: a plain-language message and a retry control; never a
 * code or technical message (9.10).
 */
export function ErrorState({
  message,
  onRetry,
  testId,
}: {
  message: ReactNode;
  onRetry?: () => void;
  testId?: string;
}) {
  const { t } = useTranslation();
  return (
    <div
      role="alert"
      data-testid={testId}
      className="border-destructive/40 bg-card flex flex-wrap items-center gap-3 rounded-lg border p-4"
    >
      <CircleAlert aria-hidden="true" className="text-destructive size-5" />
      <p className="text-destructive text-sm">{message}</p>
      {onRetry && (
        <Button
          type="button"
          variant="outline"
          className="ms-auto min-h-11"
          onClick={onRetry}
        >
          {t("common.retry")}
        </Button>
      )}
    </div>
  );
}
