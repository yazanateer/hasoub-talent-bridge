import { useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation } from "react-router";

import { Button } from "@/components/ui/button";
import type { SelfServiceRole } from "@/lib/auth/authApi";
import { googleErrorKey, startGoogle } from "@/lib/auth/googleApi";
import { leaveFor, rememberGoogleStart } from "@/lib/auth/googleFlow";

interface Props {
  intent: "sign_in" | "sign_up" | "link";
  /**
   * For a sign-up: the Role chosen on the page. When it returns undefined the
   * page shows its own "choose a Role" error and nothing starts (3.1).
   */
  role?: () => SelfServiceRole | undefined;
  /** A same-origin path to come back to after signing in. */
  returnTo?: string | null;
}

/**
 * "Sign in with Google" / "Sign up with Google", following Google's button
 * guidelines: the multicolour G mark on a neutral surface with the label in the
 * selected language (google-sign-in 1.6, 1.7, 8.2).
 */
export function GoogleSignInButton({ intent, role, returnTo }: Props) {
  const { t } = useTranslation();
  const location = useLocation();
  const [pending, setPending] = useState(false);
  // A message the callback page sent back here (cancelled, failed...).
  const returned = (location.state as { googleMessage?: string } | null)
    ?.googleMessage;
  const [error, setError] = useState<string | null>(returned ?? null);

  async function start() {
    if (pending) return;
    let chosen: SelfServiceRole | undefined;
    if (intent === "sign_up") {
      chosen = role?.();
      if (!chosen) return;
    }
    setError(null);
    setPending(true);
    try {
      const { authorization_url } = await startGoogle({
        intent,
        ...(chosen ? { role: chosen } : {}),
        ...(returnTo ? { return_to: returnTo } : {}),
      });
      rememberGoogleStart(location.pathname);
      leaveFor(authorization_url);
    } catch (failure) {
      setError(googleErrorKey(failure));
      setPending(false);
    }
  }

  const label =
    intent === "sign_up"
      ? t("auth.google.signUp")
      : intent === "link"
        ? t("auth.google.methods.link")
        : t("auth.google.signIn");

  return (
    <div className="flex flex-col gap-2">
      <Button
        type="button"
        variant="outline"
        className="h-10 w-full gap-3"
        aria-busy={pending || undefined}
        disabled={pending}
        onClick={() => void start()}
        data-testid="google-sign-in"
      >
        <img
          src="/google-g.svg"
          alt=""
          width={18}
          height={18}
          className="shrink-0"
        />
        <span>{pending ? t("auth.google.starting") : label}</span>
      </Button>
      {error && (
        <p role="alert" className="text-destructive text-sm">
          {t(error)}
        </p>
      )}
    </div>
  );
}
