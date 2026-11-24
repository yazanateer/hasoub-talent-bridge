import { cn } from "cn";
import { type ReactNode, useId } from "react";

interface PanelProps {
  title: ReactNode;
  children: ReactNode;
  /** Controls at the end of the heading row. */
  actions?: ReactNode;
  description?: ReactNode;
  id?: string;
  className?: string;
  testId?: string;
}

/**
 * A bordered group of related content with a heading (requirement 9.7). One
 * border style everywhere; no shadow, gradient or animation.
 */
export function Panel({
  title,
  children,
  actions,
  description,
  id,
  className,
  testId,
}: PanelProps) {
  const headingId = useId();
  return (
    <section
      id={id}
      data-testid={testId}
      aria-labelledby={headingId}
      className={cn(
        "bg-card wide:p-6 flex scroll-mt-20 flex-col gap-4 rounded-lg border p-4",
        className,
      )}
    >
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex flex-col gap-1">
          <h2 id={headingId} className="text-lg font-semibold">
            {title}
          </h2>
          {description && (
            <p className="text-muted-foreground text-sm">{description}</p>
          )}
        </div>
        {actions && (
          <div className="ms-auto flex flex-wrap items-center gap-2">
            {actions}
          </div>
        )}
      </div>
      {children}
    </section>
  );
}
