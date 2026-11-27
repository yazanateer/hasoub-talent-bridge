import type { ReactNode } from "react";
import { Outlet } from "react-router";

import { BrandMark } from "@/components/layout/BrandMark";
import { DocumentTitleProvider } from "@/components/layout/DocumentTitle";
import { LanguageSwitcher } from "@/components/layout/LanguageSwitcher";
import { MAIN_CONTENT_ID, SkipLink } from "@/components/layout/SkipLink";
import { useShellNavigationEffects } from "@/components/layout/useShellNavigationEffects";

/**
 * Frame of the public screens (landing, sign-in, register, verify, reset):
 * name and language switcher outside any app navigation (requirement 5.7).
 */
export function PublicLayout({ children }: { children?: ReactNode }) {
  return (
    <DocumentTitleProvider>
      <PublicFrame>{children}</PublicFrame>
    </DocumentTitleProvider>
  );
}

function PublicFrame({ children }: { children?: ReactNode }) {
  useShellNavigationEffects("pageTitles.notFound");
  return (
    <div className="bg-background flex min-h-screen flex-col">
      <SkipLink />
      <header data-actions className="bg-card border-b">
        <div className="wide:px-6 mx-auto flex min-h-14 w-full max-w-6xl flex-wrap items-center gap-3 px-4 py-2">
          <BrandMark to="/" />
          <div className="ms-auto">
            <LanguageSwitcher />
          </div>
        </div>
      </header>
      <main
        id={MAIN_CONTENT_ID}
        tabIndex={-1}
        className="flex flex-1 flex-col outline-none"
      >
        {children ?? <Outlet />}
      </main>
    </div>
  );
}
