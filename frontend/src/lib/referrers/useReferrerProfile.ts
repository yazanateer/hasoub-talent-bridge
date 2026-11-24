import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  fetchOwnReferrerProfile,
  type ReferrerProfileInput,
  submitReferrerProfile,
  updateReferrerProfile,
} from "@/lib/referrers/referrersApi";

export const OWN_REFERRER_PROFILE_QUERY_KEY = [
  "referrers",
  "me",
  "profile",
] as const;

/** ``data`` is null when the Referrer has not submitted a profile yet. */
export function useReferrerProfile({ enabled = true } = {}) {
  return useQuery({
    queryKey: OWN_REFERRER_PROFILE_QUERY_KEY,
    queryFn: fetchOwnReferrerProfile,
    retry: false,
    enabled,
  });
}

export function useSubmitReferrerProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ReferrerProfileInput) => submitReferrerProfile(body),
    onSuccess: (profile) => {
      queryClient.setQueryData(OWN_REFERRER_PROFILE_QUERY_KEY, profile);
    },
  });
}

export function useUpdateReferrerProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: ReferrerProfileInput) => updateReferrerProfile(body),
    onSuccess: (profile) => {
      queryClient.setQueryData(OWN_REFERRER_PROFILE_QUERY_KEY, profile);
    },
  });
}
