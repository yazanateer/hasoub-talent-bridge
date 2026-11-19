import { useReferrerProfile } from "@/lib/referrers/useReferrerProfile";

/** Whether the signed-in Referrer may start and post (threads 23.5); UI only. */
export function useReferrerApproved(): {
  approved: boolean;
  isPending: boolean;
} {
  const profile = useReferrerProfile();
  return {
    approved: profile.data?.approval_state === "Approved",
    isPending: profile.isPending,
  };
}
