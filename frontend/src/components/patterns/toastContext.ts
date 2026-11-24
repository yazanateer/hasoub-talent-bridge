import { createContext, type ReactNode, useContext } from "react";

/** Minimum time a status message stays visible (requirement 9.17). */
export const TOAST_DURATION_MS = 6_000;

export interface ToastInput {
  message: ReactNode;
  tone?: "success" | "error";
  /** Optional trailing content, such as a link to the next page. */
  action?: ReactNode;
}

export interface ToastItem extends ToastInput {
  id: number;
}

export interface ToastContextValue {
  show: (toast: ToastInput) => void;
  dismiss: (id: number) => void;
  toasts: readonly ToastItem[];
}

export const ToastContext = createContext<ToastContextValue | null>(null);

function noop(): void {}

/** Shows a status message; a no-op outside a `ToastProvider`. */
export function useToast(): (toast: ToastInput) => void {
  const context = useContext(ToastContext);
  return context?.show ?? noop;
}
