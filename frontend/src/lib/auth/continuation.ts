export type CvStatus = "confirmed" | "not_confirmed" | "unknown";

export type MatchIntentDestination = "register" | "cv" | "matches";

/**
 * Where a Candidate who chose "Match my CV" continues after sign-in.
 * No Candidate record -> register; confirmed CV -> matches; otherwise the CV
 * page (an `unknown` status shows the CV page with an error).
 */
export function matchIntentDestination(input: {
  hasRecord: boolean;
  cv: CvStatus;
}): MatchIntentDestination {
  if (!input.hasRecord) return "register";
  return input.cv === "confirmed" ? "matches" : "cv";
}
