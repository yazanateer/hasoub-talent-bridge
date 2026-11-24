import { X } from "lucide-react";
import {
  type ReactNode,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";

import {
  TOAST_DURATION_MS,
  ToastContext,
  type ToastInput,
  type ToastItem,
} from "@/components/patterns/toastContext";

/**
 * Status messages for completed or failed actions. Announced to assistive
 * technology, visible for at least 5 seconds unless dismissed, and never
 * trapping focus (requirement 9.17). Design D2: own provider, no dependency.
 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => {
    setToasts((current) => current.filter((toast) => toast.id !== id));
  }, []);

  const show = useCallback((toast: ToastInput) => {
    const id = nextId.current++;
    setToasts((current) => [...current, { ...toast, id }]);
  }, []);

  const value = useMemo(
    () => ({ show, dismiss, toasts }),
    [show, dismiss, toasts],
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      <ToastRegion />
    </ToastContext.Provider>
  );
}

function ToastRegion() {
  const { t } = useTranslation();
  const context = useContext(ToastContext);
  if (!context || context.toasts.length === 0) return null;
  return (
    <div
      role="region"
      aria-label={t("shell.notifications")}
      className="wide:start-auto wide:end-6 wide:bottom-6 pointer-events-none fixed inset-x-4 bottom-4 z-50 flex flex-col items-end gap-2"
    >
      {context.toasts.map((toast) => (
        <ToastCard key={toast.id} toast={toast} onDismiss={context.dismiss} />
      ))}
    </div>
  );
}

function ToastCard({
  toast,
  onDismiss,
}: {
  toast: ToastItem;
  onDismiss: (id: number) => void;
}) {
  const { t } = useTranslation();
  useEffect(() => {
    const timer = window.setTimeout(
      () => onDismiss(toast.id),
      TOAST_DURATION_MS,
    );
    return () => window.clearTimeout(timer);
  }, [toast.id, onDismiss]);
  const isError = toast.tone === "error";
  return (
    <div
      role={isError ? "alert" : "status"}
      data-testid="toast"
      className={`bg-card pointer-events-auto flex w-full max-w-sm items-start gap-3 rounded-lg border p-3 text-sm ${
        isError ? "border-destructive/50" : "border-brand/40"
      }`}
    >
      <div className="flex min-w-0 flex-1 flex-col gap-1.5">
        <div className={isError ? "text-destructive" : undefined}>
          {toast.message}
        </div>
        {toast.action}
      </div>
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-label={t("common.dismiss")}
        onClick={() => onDismiss(toast.id)}
      >
        <X aria-hidden="true" />
      </Button>
    </div>
  );
}
