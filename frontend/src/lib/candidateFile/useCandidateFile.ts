import { useMutation, useQuery } from "@tanstack/react-query";

import {
  fetchAdminCvFileUrl,
  fetchAdminFile,
  fetchOwnFile,
} from "@/lib/candidateFile/candidateFileApi";

export function adminFileQueryKey(recordId: string) {
  return ["candidate-file", "admin", recordId] as const;
}

export const OWN_FILE_QUERY_KEY = ["candidate-file", "me"] as const;

export function useAdminCandidateFile(recordId: string) {
  return useQuery({
    queryKey: adminFileQueryKey(recordId),
    queryFn: () => fetchAdminFile(recordId),
    retry: false,
  });
}

export function useOwnCandidateFile() {
  return useQuery({
    queryKey: OWN_FILE_QUERY_KEY,
    queryFn: fetchOwnFile,
    retry: false,
  });
}

/** Mints a fresh time-limited link on every call; never cached. */
export function useAdminCvFileUrl(recordId: string) {
  return useMutation({
    mutationFn: (versionId: string) => fetchAdminCvFileUrl(recordId, versionId),
  });
}
