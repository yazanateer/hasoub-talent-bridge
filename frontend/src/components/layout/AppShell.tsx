import { useTranslation } from "react-i18next";
import type { ReactNode } from "react";
import { Outlet } from "react-router";

import { AssistantButton } from "@/components/assistant/AssistantButton";
import { AccountMenu } from "@/components/layout/AccountMenu";
import { BrandMark } from "@/components/layout/BrandMark";
import { DocumentTitleProvider } from "@/components/layout/DocumentTitle";
import { LanguageSwitcher } from "@/components/layout/LanguageSwitcher";
import { NavSheet } from "@/components/layout/NavSheet";
import { SideNav } from "@/components/layout/SideNav";
import { MAIN_CONTENT_ID, SkipLink } from "@/components/layout/SkipLink";
import { useShellNavigationEffects } from "@/components/layout/useShellNavigationEffects";
import { LoadingState } from "@/components/patterns/PageStates";
import { useSession } from "@/lib/auth/useSession";
import { buildNav } from "@/lib/nav/navConfig";
import { useNavContext } from "@/lib/nav/useNavContext";
import { landingPath } from "@/lib/routes/access";

/**
 * The persistent frame of every signed-in page (requirement 5): skip link,
 * header with name, language switcher and account menu, the Role's
 * navigation (beside the content when wide, in a sheet when narrow) and the
 * one `<main>` landmark.
 */
export function AppShell({ children }: { children?: ReactNode }) {
  return (
    <DocumentTitleProvider>
      <ShellFrame>{children}</ShellFrame>
    </DocumentTitleProvider>
  );
}

function ShellFrame({ children }: { children?: ReactNode }) {
  const { t } = useTranslation();
  const { session } = useSession();
  const navContext = useNavContext(session?.role);
  useShellNavigationEffects();

  const items = session ? buildNav(session.role, navContext) : [];

  return (
    <div className="bg-background flex min-h-screen flex-col">
      <SkipLink />
      <header data-actions className="bg-card sticky top-0 z-40 border-b">
        <div className="wide:px-6 flex min-h-14 flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2">
          {session && <NavSheet items={items} />}
          <BrandMark to={session ? landingPath(session.role) : "/"} />
          <div className="ms-auto flex flex-wrap items-center justify-end gap-2">
            {session && (
              <AssistantButton key={session.id} role={session.role} />
            )}
            <LanguageSwitcher />
            {session && <AccountMenu session={session} />}
          </div>
        </div>
      </header>
      <div className="flex flex-1">
        {session && (
          <nav
            aria-label={t("nav.label")}
            className="bg-card wide:block sticky top-14 hidden h-[calc(100vh-3.5rem)] w-64 shrink-0 overflow-y-auto border-e p-3"
          >
            <SideNav items={items} idPrefix="side" />
          </nav>
        )}
        <main
          id={MAIN_CONTENT_ID}
          tabIndex={-1}
          className="min-w-0 flex-1 outline-none"
        >
          {session ? (children ?? <Outlet />) : <LoadingState />}
        </main>
      </div>
    </div>
  );
}
