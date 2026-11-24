import { createContext, useContext, useEffect } from "react";
import { useLocation } from "react-router";

export interface TitleOverride {
  pathname: string;
  title: string;
}

export interface DocumentTitleContextValue {
  override: TitleOverride | null;
  setOverride: (value: TitleOverride | null) => void;
}

export const DocumentTitleContext =
  createContext<DocumentTitleContextValue | null>(null);

/** The page title override registered for the current address, if any. */
export function useTitleOverride(): string | undefined {
  const context = useContext(DocumentTitleContext);
  const { pathname } = useLocation();
  return context?.override?.pathname === pathname
    ? context.override.title
    : undefined;
}

/** Lets a page replace the route's default tab title (requirement 5.12). */
export function useDocumentTitle(title: string | undefined): void {
  const context = useContext(DocumentTitleContext);
  const setOverride = context?.setOverride;
  const { pathname } = useLocation();
  useEffect(() => {
    if (!setOverride || !title) return;
    setOverride({ pathname, title });
    return () => setOverride(null);
  }, [setOverride, pathname, title]);
}
