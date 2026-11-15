import type { ReactNode } from "react";

interface BidiTextProps {
  children: ReactNode;
  /** Render a paragraph (for multi-line text) instead of an inline span. */
  block?: boolean;
  className?: string;
}

/**
 * User-entered text with automatic direction, so an English title inside an
 * Arabic page (or the reverse) lays out correctly (referrers-and-jobs 18.8).
 */
export function BidiText({
  children,
  block = false,
  className,
}: BidiTextProps) {
  return block ? (
    <p dir="auto" className={className}>
      {children}
    </p>
  ) : (
    <span dir="auto" className={className}>
      {children}
    </span>
  );
}
