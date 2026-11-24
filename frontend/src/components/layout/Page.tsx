import { cn } from "cn";
import type { ReactNode } from "react";

const WIDTH = {
  content: "max-w-5xl",
  form: "max-w-2xl",
  wide: "max-w-6xl",
} as const;

interface PageProps {
  /** `content` for lists and detail pages, `form` for single forms. */
  width?: keyof typeof WIDTH;
  children: ReactNode;
  className?: string;
}

/**
 * The content wrapper of every signed-in page (requirement 9.2): one maximum
 * width per page kind, one padding and one gap between sections. It renders no
 * landmark; the shell owns the main landmark.
 */
export function Page({ width = "content", children, className }: PageProps) {
  return (
    <div
      className={cn(
        "wide:px-6 wide:py-8 mx-auto flex w-full flex-col gap-6 px-4 py-6",
        WIDTH[width],
        className,
      )}
    >
      {children}
    </div>
  );
}
