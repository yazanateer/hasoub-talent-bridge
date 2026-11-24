import type { ReactNode } from "react";
import { Link } from "react-router";

/** A text link on the authentication screens, in the accent colour. */
export function AuthLink({
  to,
  children,
}: {
  to: string;
  children: ReactNode;
}) {
  return (
    <Link
      to={to}
      className="text-brand font-medium underline-offset-4 hover:underline"
    >
      {children}
    </Link>
  );
}
