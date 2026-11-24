import type { ReactNode } from "react";

/**
 * Centered card holding the one level-one heading of an authentication
 * screen (requirements 9.1, 10.7).
 */
export function AuthCard({
  title,
  description,
  children,
  footer,
}: {
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  footer?: ReactNode;
}) {
  return (
    <div className="wide:items-center flex flex-1 items-start justify-center px-4 py-10">
      <div className="bg-card wide:p-8 flex w-full max-w-md flex-col gap-6 rounded-lg border p-6">
        <div className="flex flex-col gap-1.5">
          <h1 className="text-2xl font-semibold tracking-tight">{title}</h1>
          {description && (
            <div className="text-muted-foreground text-sm">{description}</div>
          )}
        </div>
        {children}
        {footer && (
          <div className="text-muted-foreground flex flex-col gap-2 border-t pt-4 text-sm">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
