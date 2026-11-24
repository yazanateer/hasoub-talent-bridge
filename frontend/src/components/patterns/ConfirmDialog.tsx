import type { ReactElement, ReactNode } from "react";
import { useTranslation } from "react-i18next";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";

interface ConfirmDialogProps {
  /** The control that opens the dialog; focus returns to it on close. */
  trigger: ReactElement;
  title: ReactNode;
  /** Names the object and the action (requirement 9.14). */
  description: ReactNode;
  /** Label of the confirm control: the action's name. */
  actionLabel: string;
  onConfirm: () => void;
  destructive?: boolean;
}

/**
 * Modal confirmation for a destructive or hard-to-reverse action. Base UI
 * traps focus, closes on Escape and returns focus to the trigger
 * (requirements 9.14-9.16); the action runs only on confirm.
 */
export function ConfirmDialog({
  trigger,
  title,
  description,
  actionLabel,
  onConfirm,
  destructive,
}: ConfirmDialogProps) {
  const { t } = useTranslation();
  return (
    <AlertDialog>
      <AlertDialogTrigger render={trigger} />
      <AlertDialogContent className="max-w-md! p-6">
        <AlertDialogHeader>
          <AlertDialogTitle className="text-lg font-semibold">
            {title}
          </AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter className="bg-card -mx-6 -mb-6">
          <AlertDialogCancel>{t("common.cancel")}</AlertDialogCancel>
          <AlertDialogAction
            variant={destructive ? "destructive" : "default"}
            onClick={onConfirm}
            render={<AlertDialogCancel />}
          >
            {actionLabel}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
