import { Menu } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { SideNav } from "@/components/layout/SideNav";
import { Button } from "@/components/ui/button";
import {
  Sheet,
  SheetContent,
  SheetTitle,
  SheetTrigger,
} from "@/components/ui/sheet";
import type { NavItem } from "@/lib/nav/navConfig";

/**
 * Narrow-viewport navigation behind a labelled menu control. Escape and the
 * control close it and return focus to the control (Base UI dialog); choosing
 * an entry closes it (requirements 5.9, 5.10).
 */
export function NavSheet({ items }: { items: readonly NavItem[] }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetTrigger
        render={
          <Button
            variant="ghost"
            size="icon-lg"
            className="wide:hidden"
            aria-label={t("shell.menu")}
          />
        }
      >
        <Menu aria-hidden="true" />
      </SheetTrigger>
      <SheetContent
        side="left"
        closeLabel={t("shell.closeMenu")}
        className="w-72 p-4"
      >
        <SheetTitle className="pe-10">{t("nav.label")}</SheetTitle>
        <nav aria-label={t("nav.label")} className="overflow-y-auto">
          <SideNav
            items={items}
            idPrefix="sheet"
            onNavigate={() => setOpen(false)}
          />
        </nav>
      </SheetContent>
    </Sheet>
  );
}
