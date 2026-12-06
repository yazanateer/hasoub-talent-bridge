import type { Account } from "@/lib/auth/authApi";
import type { GoogleOutcome } from "@/lib/auth/googleApi";
import { clearIntent } from "@/lib/auth/returnIntent";
import {
  postSignInDestination,
  takeReturnLocation,
} from "@/lib/auth/returnLocation";
import { CANDIDATE_REGISTER_PATH } from "@/lib/candidates/paths";

export interface Landing {
  to: string;
  state?: { prefillName: string };
}

/**
 * Where a person goes after signing in with Google (google-sign-in 3.5, 3.7): a
 * new Candidate goes straight to the registration form with the Google name
 * offered, everyone else to where a password sign-in would take them. The
 * stored Return_Target stays in the browser (public-job-board-cv-match 3.5):
 * a new Candidate keeps it for the registration page, an existing account
 * consumes it, and a Referrer or HL_Admin discards it with the Intent (3.6).
 */
export function googleLanding(
  account: Account,
  outcome: Pick<GoogleOutcome, "new_account" | "return_to" | "name">,
): Landing {
  if (outcome.new_account && account.role === "Candidate") {
    return {
      to: CANDIDATE_REGISTER_PATH,
      ...(outcome.name ? { state: { prefillName: outcome.name } } : {}),
    };
  }
  const stored = takeReturnLocation();
  if (account.role !== "Candidate") clearIntent();
  return {
    to: postSignInDestination(account.role, stored ?? outcome.return_to),
  };
}
