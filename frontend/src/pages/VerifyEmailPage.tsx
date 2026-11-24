import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { useSearchParams } from "react-router";

import { AuthLink } from "@/components/auth/AuthLink";
import { ResendRequestForm } from "@/components/auth/ResendRequestForm";
import { AuthCard } from "@/components/layout/AuthCard";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { classifyAuthError } from "@/lib/auth/authApi";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { forgetVerification, verifyOnce } from "@/lib/auth/verification";

type Status = "pending" | "success" | "invalid" | "unavailable";

/**
 * Opens `/verify-email?token=…` (requirement 2): one request per token per
 * page load, then success, link-unusable with a resend form, or a retryable
 * error that resends the same token.
 */
export function VerifyEmailPage() {
  const { t } = useTranslation();
  const [params] = useSearchParams();
  const token = params.get("token")?.trim() ?? "";
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{
    key: string;
    status: Exclude<Status, "pending">;
  } | null>(null);
  const requestKey = `${token}#${attempt}`;

  useEffect(() => {
    if (!token) return;
    let active = true;
    verifyOnce(token).then(
      () => {
        if (active) setResult({ key: requestKey, status: "success" });
      },
      (error: unknown) => {
        if (!active) return;
        const failure = classifyAuthError(error);
        setResult({
          key: requestKey,
          status:
            failure.kind === "invalid_token" || failure.kind === "validation"
              ? "invalid"
              : "unavailable",
        });
      },
    );
    return () => {
      active = false;
    };
  }, [token, requestKey]);

  const status: Status = !token
    ? "invalid"
    : result?.key === requestKey
      ? result.status
      : "pending";

  const retry = () => {
    forgetVerification(token);
    setAttempt((value) => value + 1);
  };

  return (
    <AuthCard
      title={t("auth.verify.title")}
      footer={<AuthLink to={SIGN_IN_PATH}>{t("auth.links.signIn")}</AuthLink>}
    >
      {status === "pending" && (
        <LoadingState
          label={t("auth.verify.pending")}
          testId="verify-pending"
        />
      )}
      {status === "success" && (
        <p role="status" data-testid="verify-success">
          {t("auth.verify.success")}
        </p>
      )}
      {status === "invalid" && (
        <div className="flex flex-col gap-4" data-testid="verify-invalid">
          <p role="alert">{t("auth.verify.invalid")}</p>
          <ResendRequestForm />
        </div>
      )}
      {status === "unavailable" && (
        <ErrorState
          message={t("auth.verify.unavailable")}
          onRetry={retry}
          testId="verify-unavailable"
        />
      )}
    </AuthCard>
  );
}

export default VerifyEmailPage;
