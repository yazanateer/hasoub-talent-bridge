import type { Account } from "@/lib/auth/authApi";
import type { GoogleOutcome } from "@/lib/auth/googleApi";
import { postSignInDestination } from "@/lib/auth/returnLocation";
import { CANDIDATE_REGISTER_PATH } from "@/lib/candidates/paths";

export interface Landing {
  to: string;
  state?: { prefillName: string };
}

/**
 * Where a person goes after signing in with Google (google-sign-in 3.5, 3.7): a
 * new Candidate goes straight to the registration form with the Google name
 * offered, everyone else to where a password sign-in would take them.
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
  return { to: postSignInDestination(account.role, outcome.return_to) };
}
