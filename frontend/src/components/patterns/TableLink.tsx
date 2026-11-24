import type { ReactNode } from "react";
import { Link } from "react-router";

/** The record link in a table's first column. */
export function TableLink({
  to,
  children,
}: {
  to: string;
  children: ReactNode;
}) {
  return (
    <Link
      to={to}
      className="text-foreground font-medium underline-offset-4 hover:underline"
    >
      {children}
    </Link>
  );
}
