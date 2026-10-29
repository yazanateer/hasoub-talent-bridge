import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type CvDocument,
  confirmCv,
  fetchCvFileAccess,
  fetchExtraction,
  fetchOwnCv,
  retryCvParse,
  submitCorrections,
  uploadCv,
} from "@/lib/cv/cvApi";

export const OWN_CV_QUERY_KEY = ["cv", "me"] as const;
const extractionKey = (versionId: string) =>
  ["cv", "extraction", versionId] as const;

/** Poll while the current version is being processed. */
const POLL_MS = 3_000;

export function useCvDocument() {
  return useQuery({
    queryKey: OWN_CV_QUERY_KEY,
    queryFn: fetchOwnCv,
    retry: false,
    refetchInterval: (query) => {
      const document = query.state.data as CvDocument | null | undefined;
      const current = document?.versions.find((v) => v.is_current);
      return current &&
        (current.parse_status === "Uploaded" ||
          current.parse_status === "Parsing")
        ? POLL_MS
        : false;
    },
  });
}

export function useUploadCv() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (file: File) => uploadCv(file),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: OWN_CV_QUERY_KEY }),
  });
}

export function useCvExtraction(versionId: string | undefined) {
  return useQuery({
    queryKey: extractionKey(versionId ?? ""),
    queryFn: () => fetchExtraction(versionId ?? ""),
    enabled: Boolean(versionId),
    retry: false,
  });
}

export function useSubmitCvCorrections(versionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (corrections: Record<string, string>) =>
      submitCorrections(versionId, corrections),
    onSuccess: () =>
      Promise.all([
        queryClient.invalidateQueries({ queryKey: OWN_CV_QUERY_KEY }),
        queryClient.invalidateQueries({ queryKey: extractionKey(versionId) }),
      ]),
  });
}

export function useConfirmCv(versionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (corrections: Record<string, string>) =>
      confirmCv(versionId, corrections),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: OWN_CV_QUERY_KEY }),
  });
}

export function useRetryCvParse(versionId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => retryCvParse(versionId),
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: OWN_CV_QUERY_KEY }),
  });
}

/** Mints a fresh time-limited link on demand; never cached. */
export function useCvFileAccess() {
  return useMutation({
    mutationFn: (versionId: string) => fetchCvFileAccess(versionId),
  });
}
