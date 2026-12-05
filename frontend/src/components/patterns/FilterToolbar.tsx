import { cn } from "cn";
import { RotateCcw } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";

interface FilterToolbarProps {
  children: ReactNode;
  onReset: () => void;
  resetDisabled?: boolean;
  /** Accessible name of the search region. */
  label: string;
  /** Extra classes for the reset control, e.g. a 44 px touch target. */
  resetClassName?: string;
}

/**
 * Search and filters above a list, each control with a visible label, plus
 * one control that resets everything to its default (requirement 9.5).
 */
export function FilterToolbar({
  children,
  onReset,
  resetDisabled,
  label,
  resetClassName,
}: FilterToolbarProps) {
  const { t } = useTranslation();
  return (
    <div
      role="search"
      aria-label={label}
      className="bg-card flex flex-wrap items-end gap-3 rounded-lg border p-3"
    >
      {children}
      <Button
        type="button"
        variant="outline"
        size="lg"
        className={cn("ms-auto", resetClassName)}
        onClick={onReset}
        disabled={resetDisabled}
      >
        <RotateCcw aria-hidden="true" data-icon="inline-start" />
        {t("common.reset")}
      </Button>
    </div>
  );
}

/** Shared class for native inputs and selects inside a toolbar or form. */
export const FIELD_CONTROL_CLASS =
  "border-input bg-card focus-visible:border-ring focus-visible:ring-ring h-9 w-full rounded-md border px-3 text-sm outline-none focus-visible:ring-3 aria-invalid:border-destructive";
