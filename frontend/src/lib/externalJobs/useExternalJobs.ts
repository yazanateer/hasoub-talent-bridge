import {
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";

import type { Role } from "@/lib/auth/authApi";
import {
  approveReviewItem,
  approveSource,
  createCompany,
  createSource,
  disableSource,
  enableSource,
  fetchCompanies,
  fetchCompany,
  fetchNeedsProcessing,
  fetchReviewCount,
  fetchReviewItem,
  fetchReviewQueue,
  fetchRun,
  fetchRuns,
  fetchTriggerState,
  rejectReviewItem,
  retryNormalization,
  type ReviewApproveInput,
  type ReviewItemDetail,
  type ReviewQueueFilters,
  type ReviewRejectInput,
  type SourceInput,
  startRun,
  updateCompany,
  updateSource,
} from "@/lib/externalJobs/externalJobsApi";

export const EXTERNAL_JOBS_QUERY_KEY = ["externalJobs"] as const;
const COMPANIES_KEY = [...EXTERNAL_JOBS_QUERY_KEY, "companies"] as const;
const RUNS_KEY = [...EXTERNAL_JOBS_QUERY_KEY, "runs"] as const;
const TRIGGER_KEY = [...EXTERNAL_JOBS_QUERY_KEY, "trigger"] as const;
export const REVIEW_QUEUE_KEY = [
  ...EXTERNAL_JOBS_QUERY_KEY,
  "reviewQueue",
] as const;
export const REVIEW_COUNT_KEY = [
  ...EXTERNAL_JOBS_QUERY_KEY,
  "reviewCount",
] as const;
const NEEDS_PROCESSING_KEY = [
  ...EXTERNAL_JOBS_QUERY_KEY,
  "needsProcessing",
] as const;

/** While a run is active, the trigger state and the run list refresh this often. */
export const ACTIVE_RUN_POLL_MS = 3000;

export function reviewItemQueryKey(reviewItemId: string) {
  return [...EXTERNAL_JOBS_QUERY_KEY, "reviewItem", reviewItemId] as const;
}

// -- companies and sources ------------------------------------------------------

export function useExternalCompanies() {
  return useQuery({ queryKey: COMPANIES_KEY, queryFn: fetchCompanies });
}

export function useExternalCompany(companyId: string | undefined) {
  return useQuery({
    queryKey: [...COMPANIES_KEY, companyId ?? ""],
    queryFn: () => fetchCompany(companyId!),
    enabled: Boolean(companyId),
    retry: false,
  });
}

function useCompaniesMutation<TArgs, TResult>(
  action: (args: TArgs) => Promise<TResult>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSettled: () => queryClient.invalidateQueries({ queryKey: COMPANIES_KEY }),
  });
}

export function useCreateCompany() {
  return useCompaniesMutation((displayName: string) =>
    createCompany(displayName),
  );
}

export function useUpdateCompany(companyId: string) {
  return useCompaniesMutation((displayName: string) =>
    updateCompany(companyId, displayName),
  );
}

export function useCreateSource(companyId: string) {
  return useCompaniesMutation((body: SourceInput) =>
    createSource(companyId, body),
  );
}

interface SourceRef {
  companyId: string;
  sourceId: string;
}

export function useUpdateSource() {
  return useCompaniesMutation(
    ({
      companyId,
      sourceId,
      body,
    }: SourceRef & { body: Partial<SourceInput> }) =>
      updateSource(companyId, sourceId, body),
  );
}

export function useApproveSource() {
  return useCompaniesMutation(
    ({ companyId, sourceId, note }: SourceRef & { note: string }) =>
      approveSource(companyId, sourceId, note),
  );
}

export function useDisableSource() {
  return useCompaniesMutation(({ companyId, sourceId }: SourceRef) =>
    disableSource(companyId, sourceId),
  );
}

export function useEnableSource() {
  return useCompaniesMutation(({ companyId, sourceId }: SourceRef) =>
    enableSource(companyId, sourceId),
  );
}

// -- ingestion runs -----------------------------------------------------------------

/** The manual trigger and the active run; polled while a run is active (6.2, 23.7). */
export function useTriggerState() {
  return useQuery({
    queryKey: TRIGGER_KEY,
    queryFn: fetchTriggerState,
    refetchInterval: (query) =>
      query.state.data?.active_run_id ? ACTIVE_RUN_POLL_MS : false,
  });
}

export function useIngestionRuns(polling: boolean) {
  return useQuery({
    queryKey: RUNS_KEY,
    queryFn: fetchRuns,
    refetchInterval: polling ? ACTIVE_RUN_POLL_MS : false,
  });
}

export function useIngestionRun(runId: string | null, polling: boolean) {
  return useQuery({
    queryKey: [...RUNS_KEY, runId ?? ""],
    queryFn: () => fetchRun(runId!),
    enabled: Boolean(runId),
    refetchInterval: polling ? ACTIVE_RUN_POLL_MS : false,
  });
}

export function useStartRun() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (sourceId: string | null) => startRun(sourceId),
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: TRIGGER_KEY });
      await queryClient.invalidateQueries({ queryKey: RUNS_KEY });
    },
  });
}

// -- review queue ---------------------------------------------------------------------

/** Oldest first, in pages; ``fetchNextPage`` follows ``next_cursor`` (15.1). */
export function useReviewQueue(filters: ReviewQueueFilters) {
  return useInfiniteQuery({
    queryKey: [...REVIEW_QUEUE_KEY, filters],
    queryFn: ({ pageParam }) => fetchReviewQueue(filters, pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
  });
}

/** The Review_Queue count for the navigation badge; HL_Admin only (24.1). */
export function useReviewQueueCount(role?: Role) {
  return useQuery({
    queryKey: REVIEW_COUNT_KEY,
    queryFn: fetchReviewCount,
    enabled: role === "HL_Admin",
  });
}

export function useNeedsProcessing() {
  return useQuery({
    queryKey: NEEDS_PROCESSING_KEY,
    queryFn: fetchNeedsProcessing,
  });
}

export function useReviewItem(reviewItemId: string | undefined) {
  return useQuery({
    queryKey: reviewItemQueryKey(reviewItemId ?? ""),
    queryFn: () => fetchReviewItem(reviewItemId!),
    enabled: Boolean(reviewItemId),
    retry: false,
  });
}

/** A decision changes the queue and its count; both are refetched (24.7). */
function useDecision<TArgs>(
  action: (args: TArgs) => Promise<ReviewItemDetail>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: action,
    onSuccess: (item) => {
      queryClient.setQueryData(reviewItemQueryKey(item.id), item);
    },
    onSettled: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: REVIEW_QUEUE_KEY }),
        queryClient.invalidateQueries({ queryKey: REVIEW_COUNT_KEY }),
        queryClient.invalidateQueries({ queryKey: NEEDS_PROCESSING_KEY }),
      ]);
    },
  });
}

export function useApproveReviewItem() {
  return useDecision(({ id, body }: { id: string; body: ReviewApproveInput }) =>
    approveReviewItem(id, body),
  );
}

export function useRejectReviewItem() {
  return useDecision(({ id, body }: { id: string; body: ReviewRejectInput }) =>
    rejectReviewItem(id, body),
  );
}

export function useRetryNormalization() {
  return useDecision((id: string) => retryNormalization(id));
}
