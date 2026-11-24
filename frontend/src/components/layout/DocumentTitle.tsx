import { type ReactNode, useMemo, useState } from "react";

import {
  DocumentTitleContext,
  type TitleOverride,
} from "@/components/layout/documentTitleContext";

/** Holds a page-provided tab title (for dynamic names) for the shell to use. */
export function DocumentTitleProvider({ children }: { children: ReactNode }) {
  const [override, setOverride] = useState<TitleOverride | null>(null);
  const value = useMemo(() => ({ override, setOverride }), [override]);
  return (
    <DocumentTitleContext.Provider value={value}>
      {children}
    </DocumentTitleContext.Provider>
  );
}
