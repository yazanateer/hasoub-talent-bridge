import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";
import { Button } from "@/components/ui/button";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { REGISTER_PATH } from "@/lib/auth/paths";
import { rememberReturnTarget } from "@/lib/auth/returnIntent";
import { candidateJobPath } from "@/lib/jobs/paths";
import { REFERRAL_REQUESTS_ENABLED } from "@/lib/referrals/config";
const linkClass =
  "text-brand inline-flex min-h-11 items-center font-medium underline-offset-4 hover:underline";
interface RequestReferralCtaProps {
  jobId: string;
  /** `referral_available` from the job response. Nothing renders unless true. */
  referralAvailable?: boolean;
  /** Defaults to the build-time setting; overridable for tests. */
  enabled?: boolean;
}
/**
 * "Request referral" for a Visitor (public-job-board-cv-match 7.3 to 7.7, 8.7).
 * The three statements are always in the page text. A click stores the job
 * path with the `request_referral` intent and offers registration and sign-in.
 * Shows no Referrer name, contact or link.
 */
export function RequestReferralCta({
  jobId,
  referralAvailable,
  enabled = REFERRAL_REQUESTS_ENABLED,
}: RequestReferralCtaProps) {
  const { t } = useTranslation();
  const [offered, setOffered] = useState(false);
  if (referralAvailable !== true) return null;
  const onClick = () => {
    rememberReturnTarget(candidateJobPath(jobId), "request_referral");
    setOffered(true);
  };
  return (
    <div
      data-testid="request-referral-cta"
      className="flex flex-col gap-2 border-t pt-3"
    >
      <Button
        variant="outline"
        size="lg"
        className="min-h-11"
        disabled={!enabled}
        aria-describedby={`referral-statements-${jobId}${enabled ? "" : ` referral-disabled-${jobId}`}`}
        onClick={onClick}
      >
        {t("publicJobs.referral.action")}
      </Button>
      {!enabled && (
        <p
          id={`referral-disabled-${jobId}`}
          data-testid="referral-disabled-reason"
          className="text-muted-foreground text-sm"
        >
          {t("publicJobs.referral.disabledReason")}
        </p>
      )}
      <ul
        id={`referral-statements-${jobId}`}
        className="text-muted-foreground list-disc ps-5 text-sm"
      >
        <li>{t("publicJobs.referral.accountNeeded")}</li>
        <li>{t("publicJobs.referral.hlReviews")}</li>
        <li>{t("publicJobs.referral.applyOnCompanySite")}</li>
      </ul>
      {offered && (
        <div
          data-testid="referral-choices"
          className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm"
        >
          <Link to={REGISTER_PATH} className={linkClass}>
            {t("publicJobs.referral.register")}
          </Link>
          <Link to={SIGN_IN_PATH} className={linkClass}>
            {t("publicJobs.referral.signIn")}
          </Link>
        </div>
      )}
    </div>
  );
}
