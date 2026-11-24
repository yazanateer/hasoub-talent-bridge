import { ChevronDown, LogOut, UserRound } from "lucide-react";
import { useTranslation } from "react-i18next";
import { useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuGroup,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { Account } from "@/lib/auth/authApi";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { useSession } from "@/lib/auth/useSession";
import { ACCOUNT_PATH } from "@/lib/routes/routes";

/** Email, Role label, account page and sign-out (requirement 5.2). */
export function AccountMenu({ session }: { session: Account }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { signOut } = useSession();
  const onSignOut = async () => {
    await signOut();
    void navigate(SIGN_IN_PATH, { replace: true });
  };
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button
            variant="outline"
            size="lg"
            aria-label={t("shell.accountMenu")}
          />
        }
      >
        <UserRound aria-hidden="true" data-icon="inline-start" />
        <span className="wide:inline hidden max-w-48 truncate" dir="ltr">
          {session.email}
        </span>
        <ChevronDown aria-hidden="true" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuGroup>
          <DropdownMenuLabel className="flex flex-col gap-0.5">
            <span
              dir="ltr"
              className="text-foreground truncate text-start text-sm"
            >
              {session.email}
            </span>
            <span className="text-muted-foreground text-xs">
              {t(`roles.${session.role}`)}
            </span>
          </DropdownMenuLabel>
        </DropdownMenuGroup>
        <DropdownMenuSeparator />
        <DropdownMenuItem onClick={() => void navigate(ACCOUNT_PATH)}>
          <UserRound aria-hidden="true" />
          {t("shell.account")}
        </DropdownMenuItem>
        <DropdownMenuItem onClick={() => void onSignOut()}>
          <LogOut aria-hidden="true" className="rtl:-scale-x-100" />
          {t("account.signOut")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
