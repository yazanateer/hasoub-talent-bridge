import type { Role } from "@/lib/auth/authApi";
import { useCandidateRecord } from "@/lib/candidates/useCandidate";
import { useNewRegistrationsCount } from "@/lib/candidates/useCandidateDirectory";
import { useReviewQueueCount } from "@/lib/externalJobs/useExternalJobs";
import type { NavContext } from "@/lib/nav/navConfig";
import { useReferrerProfile } from "@/lib/referrers/useReferrerProfile";

/**
 * The facts `buildNav` needs, from queries other pages already cache. Each
 * query runs only for the Role it concerns.
 */
export function useNavContext(role: Role | undefined): NavContext {
  const candidate = useCandidateRecord({ enabled: role === "Candidate" });
  const referrer = useReferrerProfile({ enabled: role === "Referrer" });
  const registrations = useNewRegistrationsCount(role);
  const externalReview = useReviewQueueCount(role);
  const ctx: NavContext = {};
  if (role === "Candidate" && candidate.isSuccess) {
    ctx.candidateState = candidate.data?.lifecycle_state ?? null;
  }
  if (role === "Referrer" && referrer.isSuccess) {
    ctx.referrerApproval = referrer.data?.approval_state ?? null;
  }
  if (role === "HL_Admin" && registrations.isSuccess) {
    ctx.newRegistrations = registrations.data;
  }
  if (role === "HL_Admin" && externalReview.isSuccess) {
    ctx.externalReview = externalReview.data;
  }
  return ctx;
}
