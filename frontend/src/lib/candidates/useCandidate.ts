import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type CandidateProfile,
  fetchOwnRecord,
  registerCandidate,
  updateOwnProfile,
} from "@/lib/candidates/candidatesApi";

export const OWN_RECORD_QUERY_KEY = ["candidates", "me"] as const;

export function useCandidateRecord() {
  return useQuery({
    queryKey: OWN_RECORD_QUERY_KEY,
    queryFn: fetchOwnRecord,
    retry: false,
  });
}

export function useRegisterCandidate() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (profile: CandidateProfile) => registerCandidate(profile),
    onSuccess: (record) => {
      queryClient.setQueryData(OWN_RECORD_QUERY_KEY, record);
    },
  });
}

export function useUpdateProfile() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (profile: CandidateProfile) => updateOwnProfile(profile),
    onSuccess: (record) => {
      queryClient.setQueryData(OWN_RECORD_QUERY_KEY, record);
    },
  });
}
