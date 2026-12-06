import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate } from "react-router";

import { Button } from "@/components/ui/button";
import { SIGN_IN_PATH } from "@/lib/auth/navigation";
import { REGISTER_PATH } from "@/lib/auth/paths";
import { peekIntent, rememberReturnTarget } from "@/lib/auth/returnIntent";
import { CANDIDATE_CV_PATH } from "@/lib/candidates/paths";

const linkClass =
  "text-brand inline-flex min-h-11 items-center font-medium underline-offset-4 hover:underline";

/**
 * "Match my CV" for a Visitor (public-job-board-cv-match 1). It only records
 * the intent and sends the Visitor to register or sign in; the CV is chosen
 * and uploaded after sign-in, so there is no file control here (1.3, 2.1).
 * Rendered by pages that already redirect signed-in users (1.8).
 */
export function MatchMyCvCta() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  // A pair still stored when the Visitor is back here means sign-in did not finish.
  const [interrupted] = useState(
    () => peekIntent(CANDIDATE_CV_PATH) === "match_my_cv",
  );
  const remember = () => rememberReturnTarget(CANDIDATE_CV_PATH, "match_my_cv");

  return (
    <div
      data-testid="match-my-cv-cta"
      className="bg-card border-brand/40 flex flex-col gap-2 rounded-lg border p-4"
    >
      {interrupted && (
        <p role="status" data-testid="match-my-cv-notice" className="text-sm">
          {t("publicJobs.matchMyCv.notice")}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button
          variant="brand"
          size="lg"
          className="min-h-11"
          aria-describedby="match-my-cv-explanation"
          onClick={() => {
            remember();
            void navigate(REGISTER_PATH);
          }}
        >
          {t("publicJobs.matchMyCv.action")}
        </Button>
        <Link to={SIGN_IN_PATH} className={linkClass} onClick={remember}>
          {t("publicJobs.matchMyCv.signIn")}
        </Link>
      </div>
      <ul
        id="match-my-cv-explanation"
        className="text-muted-foreground list-disc ps-5 text-sm"
      >
        <li>{t("publicJobs.matchMyCv.accountNeeded")}</li>
        <li>{t("publicJobs.matchMyCv.afterSignIn")}</li>
        <li>{t("publicJobs.matchMyCv.onlyAfterConfirm")}</li>
      </ul>
    </div>
  );
}
