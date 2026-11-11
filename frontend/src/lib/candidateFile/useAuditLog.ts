import { useInfiniteQuery } from "@tanstack/react-query";

import { fetchAuditLog } from "@/lib/candidateFile/candidateFileApi";

export function auditLogQueryKey(recordId: string) {
  return ["candidate-file", "audit-log", recordId] as const;
}

/** Cursor-paged, newest first. Fetched only while ``enabled`` (the audit tab is open). */
export function useAuditLog(recordId: string, enabled: boolean) {
  return useInfiniteQuery({
    queryKey: auditLogQueryKey(recordId),
    queryFn: ({ pageParam }) => fetchAuditLog(recordId, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
    enabled,
    retry: false,
  });
}
