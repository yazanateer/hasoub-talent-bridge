import { cn } from "cn";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";

/** Attributes a control receives to be wired to its label, help and error. */
export interface FieldControlProps {
  id: string;
  "aria-describedby"?: string;
  "aria-invalid"?: true;
  "aria-required"?: true;
}

interface FormFieldProps {
  id: string;
  label: ReactNode;
  required?: boolean;
  optional?: boolean;
  helper?: ReactNode;
  error?: ReactNode;
  children: (control: FieldControlProps) => ReactNode;
  className?: string;
}

/**
 * Label, required marker, helper text and inline error around one control,
 * linked through `aria-describedby` and `aria-invalid` (9.11, 10.4, 10.5).
 */
export function FormField({
  id,
  label,
  required,
  optional,
  helper,
  error,
  children,
  className,
}: FormFieldProps) {
  const { t } = useTranslation();
  const helperId = `${id}-help`;
  const errorId = `${id}-error`;
  const describedBy =
    [helper ? helperId : null, error ? errorId : null]
      .filter(Boolean)
      .join(" ") || undefined;
  return (
    <div className={cn("flex flex-col gap-1.5", className)}>
      <div className="flex flex-wrap items-baseline gap-1 text-sm">
        <label htmlFor={id} className="font-medium">
          {label}
        </label>
        {/* Announced through aria-required on the control (10.4). */}
        {required && (
          <span aria-hidden="true" className="text-destructive">
            *
          </span>
        )}
        {optional && (
          <span className="text-muted-foreground">{t("forms.optional")}</span>
        )}
      </div>
      {children({
        id,
        "aria-describedby": describedBy,
        "aria-invalid": error ? true : undefined,
        "aria-required": required ? true : undefined,
      })}
      {helper && (
        <p id={helperId} className="text-muted-foreground text-sm">
          {helper}
        </p>
      )}
      {error && (
        <p id={errorId} aria-live="polite" className="text-destructive text-sm">
          {error}
        </p>
      )}
    </div>
  );
}

/** Form-level error area (9.11, 9.13). */
export function FormError({
  message,
  action,
  testId,
}: {
  message?: ReactNode;
  action?: ReactNode;
  testId?: string;
}) {
  if (!message) return null;
  return (
    <div
      role="alert"
      data-testid={testId}
      className="border-destructive/40 text-destructive flex flex-wrap items-center gap-3 rounded-md border p-3 text-sm"
    >
      <span>{message}</span>
      {action}
    </div>
  );
}

/**
 * Submit control that shows a pending label and refuses a second activation
 * while the first request is in flight (9.12).
 */
export function SubmitButton({
  pending,
  pendingLabel,
  children,
  variant = "default",
  className,
  disabled,
}: {
  pending: boolean;
  pendingLabel: ReactNode;
  children: ReactNode;
  variant?: "default" | "brand";
  className?: string;
  disabled?: boolean;
}) {
  return (
    <Button
      type="submit"
      size="lg"
      variant={variant}
      disabled={pending || disabled}
      aria-busy={pending || undefined}
      className={className}
    >
      {pending ? pendingLabel : children}
    </Button>
  );
}
