import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import { Navigate } from "react-router";

import { Page } from "@/components/layout/Page";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { peekIntent } from "@/lib/auth/returnIntent";
import { type CvStatus, matchIntentDestination } from "@/lib/auth/continuation";
import {
  CANDIDATE_CV_PATH,
  CANDIDATE_REGISTER_PATH,
} from "@/lib/candidates/paths";
import {
  OWN_RECORD_QUERY_KEY,
  useCandidateRecord,
} from "@/lib/candidates/useCandidate";
import { OWN_CV_QUERY_KEY, useCvDocument } from "@/lib/cv/useCv";
import { CANDIDATE_MATCHES_PATH } from "@/lib/matching/paths";

/** How long the record and CV status checks may take before an error shows (3.9). */
export const STATUS_CHECK_TIMEOUT_MS = 5_000;

function IntentResolver({ children }: { children: ReactNode }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const record = useCandidateRecord();
  const cv = useCvDocument();
  const [attempt, setAttempt] = useState(0);
  const [timedOutAttempt, setTimedOutAttempt] = useState<number | null>(null);

  const pending = record.isPending || cv.isPending;
  useEffect(() => {
    if (!pending) return;
    const timer = window.setTimeout(
      () => setTimedOutAttempt(attempt),
      STATUS_CHECK_TIMEOUT_MS,
    );
    return () => window.clearTimeout(timer);
  }, [pending, attempt]);

  const retry = () => {
    setAttempt((value) => value + 1);
    // A hung request is dropped first, so the retry sends a new one.
    void Promise.all([
      queryClient.cancelQueries({ queryKey: OWN_RECORD_QUERY_KEY }),
      queryClient.cancelQueries({ queryKey: OWN_CV_QUERY_KEY }),
    ]).then(() =>
      Promise.all([
        queryClient.refetchQueries({ queryKey: OWN_RECORD_QUERY_KEY }),
        queryClient.refetchQueries({ queryKey: OWN_CV_QUERY_KEY }),
      ]),
    );
  };

  if (pending && timedOutAttempt === attempt) {
    // CV status is `unknown`: keep the Intent and let the Candidate retry.
    return (
      <Page width="form">
        <ErrorState message={t("cv.statusCheckFailed")} onRetry={retry} />
      </Page>
    );
  }
  if (record.isError) {
    return (
      <Page width="form">
        <ErrorState message={t("cv.statusCheckFailed")} onRetry={retry} />
      </Page>
    );
  }
  if (pending) {
    return (
      <Page width="form">
        <LoadingState />
      </Page>
    );
  }

  const current = cv.data?.versions.find((v) => v.is_current);
  const status: CvStatus = cv.isError
    ? "unknown"
    : current?.parse_status === "Confirmed"
      ? "confirmed"
      : "not_confirmed";
  const destination = matchIntentDestination({
    hasRecord: record.data != null,
    cv: status,
  });
  if (destination === "register") {
    return <Navigate to={CANDIDATE_REGISTER_PATH} replace />;
  }
  if (destination === "matches") {
    return <Navigate to={CANDIDATE_MATCHES_PATH} replace />;
  }
  // `cv`: the page itself shows upload, review or its own error.
  return <>{children}</>;
}

/**
 * Wraps the CV page. With a stored `match_my_cv` Intent for this page it sends
 * the Candidate on to registration or Matches; otherwise it renders the page
 * as it is. It never reads or clears the Intent's stored pair.
 */
export function MatchIntentGate({ children }: { children: ReactNode }) {
  const [intent] = useState(() => peekIntent(CANDIDATE_CV_PATH));
  if (intent !== "match_my_cv") return <>{children}</>;
  return <IntentResolver>{children}</IntentResolver>;
}
