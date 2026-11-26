import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";

import { AuthCard } from "@/components/layout/AuthCard";
import { completeGoogle, googleErrorKey } from "@/lib/auth/googleApi";
import { takeGoogleStart } from "@/lib/auth/googleFlow";
import { googleLanding } from "@/lib/auth/googleLanding";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { GOOGLE_CALLBACK_PATH, GOOGLE_ROLE_PATH } from "@/lib/auth/paths";
import { ACCOUNT_PATH } from "@/lib/routes/routes";
import { useSession } from "@/lib/auth/useSession";

/** What a page shows after coming back from Google (read by the Google button). */
export interface GoogleMessageState {
  googleMessage: string;
}

/**
 * Where Google sends the browser back (google-sign-in 5.3). The one-time code
 * is removed from the address and history first, then exchanged once; the
 * person lands where a password sign-in would take them, on the Role choice,
 * back on their account page, or, on a cancel or a failure, on the page they
 * started from with a plain message (7.1 to 7.4).
 */
export function GoogleCallbackPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const { signInWithTokens } = useSession();
  const handled = useRef(false);

  useEffect(() => {
    if (handled.current) return; // React may run effects twice in development
    handled.current = true;
    const params = new URLSearchParams(location.search);
    const code = params.get("code");
    const state = params.get("state");
    const cancelled = params.get("error");
    // Never leave the code in the address bar or the history.
    window.history.replaceState(null, "", GOOGLE_CALLBACK_PATH);
    const from = takeGoogleStart() ?? SIGN_IN_PATH;
    const back = (googleMessage: string) =>
      void navigate(from, {
        replace: true,
        state: { googleMessage } satisfies GoogleMessageState,
      });

    if (cancelled || !code || !state) {
      back(cancelled ? "auth.google.cancelled" : "auth.google.failed");
      return;
    }
    void (async () => {
      try {
        const outcome = await completeGoogle({ code, state });
        if (outcome.outcome === "choose_role" && outcome.ticket) {
          void navigate(GOOGLE_ROLE_PATH, {
            replace: true,
            state: { ticket: outcome.ticket, name: outcome.name },
          });
        } else if (outcome.outcome === "linked") {
          // A confirmation, not an error: the account page shows it as a notice.
          void navigate(ACCOUNT_PATH, {
            replace: true,
            state: { googleNotice: "auth.google.methods.linkedDone" },
          });
        } else if (outcome.token) {
          const account = await signInWithTokens(outcome.token);
          const landing = googleLanding(account, outcome);
          void navigate(landing.to, { replace: true, state: landing.state });
        } else {
          back("auth.google.failed");
        }
      } catch (failure) {
        back(googleErrorKey(failure));
      }
    })();
  }, [location.search, navigate, signInWithTokens]);

  return (
    <AuthCard title={t("auth.google.signIn")}>
      <p role="status" aria-live="polite" data-testid="google-callback">
        {t("auth.google.completing")}
      </p>
    </AuthCard>
  );
}

export default GoogleCallbackPage;
