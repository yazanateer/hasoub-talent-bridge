import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useLocation, useNavigate } from "react-router";

import { GoogleSignInButton } from "@/components/auth/GoogleSignInButton";
import { Panel } from "@/components/patterns/Panel";
import { Button } from "@/components/ui/button";
import { useAuthOptions } from "@/lib/auth/authOptions";
import {
  fetchSignInMethods,
  googleErrorKey,
  unlinkGoogle,
} from "@/lib/auth/googleApi";

const SIGN_IN_METHODS_QUERY_KEY = ["auth", "sign-in-methods"] as const;

/**
 * How the signed-in Account can sign in, with "Link Google" and "Remove
 * Google" (google-sign-in 4.3 to 4.5). Removing Google is offered only while
 * a password remains, so nobody locks themselves out.
 */
export function SignInMethodsPanel() {
  const { t } = useTranslation();
  const location = useLocation();
  const queryClient = useQueryClient();
  const options = useAuthOptions();
  const methods = useQuery({
    queryKey: SIGN_IN_METHODS_QUERY_KEY,
    queryFn: fetchSignInMethods,
  });
  // The callback page's confirmation after "Link Google".
  const arrived = (location.state as { googleNotice?: string } | null)
    ?.googleNotice;
  const [notice, setNotice] = useState<string | null>(arrived ?? null);
  const navigate = useNavigate();
  // Shown once: a reload must not repeat the confirmation.
  useEffect(() => {
    if (arrived) {
      void navigate(location.pathname, { replace: true, state: null });
    }
  }, [arrived, location.pathname, navigate]);
  const unlink = useMutation({
    mutationFn: unlinkGoogle,
    onSuccess: async () => {
      setNotice("auth.google.methods.unlinkedDone");
      await queryClient.invalidateQueries({
        queryKey: SIGN_IN_METHODS_QUERY_KEY,
      });
    },
  });

  if (!methods.data) return null;
  const { email, google } = methods.data;

  return (
    <Panel title={t("auth.google.methods.title")}>
      {notice && (
        <p
          role="status"
          className="bg-muted text-foreground rounded-md border p-3 text-sm"
        >
          {t(notice)}
        </p>
      )}
      <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-3 text-sm">
        <dt className="text-muted-foreground">
          {t("auth.google.methods.password")}
        </dt>
        <dd className="font-medium" data-testid="method-password">
          {t(
            email
              ? "auth.google.methods.passwordSet"
              : "auth.google.methods.passwordNotSet",
          )}
        </dd>
        <dt className="text-muted-foreground">
          {t("auth.google.methods.google")}
        </dt>
        <dd className="font-medium" data-testid="method-google">
          {t(
            google
              ? "auth.google.methods.linked"
              : "auth.google.methods.notLinked",
          )}
        </dd>
      </dl>
      {!google && options.google && (
        <div className="self-start">
          <GoogleSignInButton intent="link" />
        </div>
      )}
      {google && (
        <div className="flex flex-col gap-2">
          <Button
            variant="outline"
            className="self-start"
            disabled={!email || unlink.isPending}
            aria-describedby={!email ? "unlink-needs-password" : undefined}
            onClick={() => {
              setNotice(null);
              unlink.mutate();
            }}
          >
            {t("auth.google.methods.unlink")}
          </Button>
          {!email && (
            <p
              id="unlink-needs-password"
              className="text-muted-foreground text-sm"
            >
              {t("auth.google.methods.unlinkNeedsPassword")}
            </p>
          )}
          {unlink.error ? (
            <p role="alert" className="text-destructive text-sm">
              {t(googleErrorKey(unlink.error))}
            </p>
          ) : null}
        </div>
      )}
    </Panel>
  );
}
