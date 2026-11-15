import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as applicationsApi from "@/lib/applications/applicationsApi";
import {
  CANDIDATE_APPLICATIONS_QUERY_KEY,
  useApplicationForJob,
  useApply,
  useCandidateApplications,
  useChangeStatus,
} from "@/lib/applications/useCandidateApplications";
import {
  JOB,
  apiError,
  candidateApplication,
} from "@/test/applicationFixtures";

vi.mock("@/lib/applications/applicationsApi", () => ({
  applyToJob: vi.fn(),
  fetchOwnApplications: vi.fn(),
  fetchOwnApplicationForJob: vi.fn(),
  reportOwnStatus: vi.fn(),
}));
const api = vi.mocked(applicationsApi);

function setup() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const invalidate = vi.spyOn(queryClient, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { queryClient, invalidate, wrapper };
}

afterEach(() => vi.resetAllMocks());

describe("useCandidateApplications", () => {
  it("lists pages and follows the cursor", async () => {
    api.fetchOwnApplications
      .mockResolvedValueOnce({
        items: [candidateApplication("Submitted")],
        next_cursor: "c1",
      })
      .mockResolvedValueOnce({
        items: [candidateApplication("Stale", { id: "app-2" })],
        next_cursor: null,
      });
    const { wrapper } = setup();
    const { result } = renderHook(() => useCandidateApplications(), {
      wrapper,
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(api.fetchOwnApplications).toHaveBeenCalledWith(null);
    expect(result.current.hasNextPage).toBe(true);

    await act(async () => {
      await result.current.fetchNextPage();
    });
    expect(api.fetchOwnApplications).toHaveBeenLastCalledWith("c1");
    await waitFor(() =>
      expect(result.current.data?.pages.flatMap((p) => p.items)).toHaveLength(
        2,
      ),
    );
    expect(result.current.hasNextPage).toBe(false);
  });
});

describe("useApplicationForJob", () => {
  it("resolves to null when the candidate has no application", async () => {
    api.fetchOwnApplicationForJob.mockResolvedValue(null);
    const { wrapper } = setup();
    const { result } = renderHook(() => useApplicationForJob("job-1"), {
      wrapper,
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(result.current.data).toBeNull();
    expect(api.fetchOwnApplicationForJob).toHaveBeenCalledWith("job-1");
  });

  it("does not ask without a job id", () => {
    const { wrapper } = setup();
    renderHook(() => useApplicationForJob(undefined), { wrapper });
    expect(api.fetchOwnApplicationForJob).not.toHaveBeenCalled();
  });
});

describe("useApply", () => {
  it("stores the new application under the job and refreshes the list", async () => {
    const application = candidateApplication("Interested");
    api.applyToJob.mockResolvedValue({
      application,
      application_link: JOB.application_link,
      job_is_open: true,
      created: true,
    });
    const { queryClient, invalidate, wrapper } = setup();
    const { result } = renderHook(() => useApply(), { wrapper });

    await act(async () => {
      await result.current.mutateAsync("job-1");
    });

    expect(api.applyToJob).toHaveBeenCalledWith("job-1");
    expect(
      queryClient.getQueryData([
        ...CANDIDATE_APPLICATIONS_QUERY_KEY,
        "by-job",
        "job-1",
      ]),
    ).toEqual(application);
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: [...CANDIDATE_APPLICATIONS_QUERY_KEY, "list"],
    });
  });

  it("invalidates on a 409 and not on a 503", async () => {
    const { invalidate, wrapper } = setup();
    const { result } = renderHook(() => useApply(), { wrapper });

    api.applyToJob.mockRejectedValueOnce(
      apiError(503, "dependency_unavailable"),
    );
    await act(async () => {
      await result.current.mutateAsync("job-1").catch(() => undefined);
    });
    expect(invalidate).not.toHaveBeenCalled();

    api.applyToJob.mockRejectedValueOnce(apiError(409, "job_not_open"));
    await act(async () => {
      await result.current.mutateAsync("job-1").catch(() => undefined);
    });
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: CANDIDATE_APPLICATIONS_QUERY_KEY,
    });
  });
});

describe("useChangeStatus", () => {
  it("sends only the target status and updates the by-job entry", async () => {
    const updated = candidateApplication("Submitted");
    api.reportOwnStatus.mockResolvedValue(updated);
    const { queryClient, invalidate, wrapper } = setup();
    const { result } = renderHook(() => useChangeStatus(), { wrapper });

    await act(async () => {
      await result.current.mutateAsync({
        applicationId: "app-1",
        status: "Submitted",
      });
    });

    expect(api.reportOwnStatus).toHaveBeenCalledWith("app-1", "Submitted");
    expect(
      queryClient.getQueryData([
        ...CANDIDATE_APPLICATIONS_QUERY_KEY,
        "by-job",
        "job-1",
      ]),
    ).toEqual(updated);
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: [...CANDIDATE_APPLICATIONS_QUERY_KEY, "list"],
    });
  });

  it("invalidates every candidate application query on a 409", async () => {
    api.reportOwnStatus.mockRejectedValue(
      apiError(409, "transition_not_permitted", { current_status: "Offer" }),
    );
    const { invalidate, wrapper } = setup();
    const { result } = renderHook(() => useChangeStatus(), { wrapper });

    await act(async () => {
      await result.current
        .mutateAsync({ applicationId: "app-1", status: "Interviewing" })
        .catch(() => undefined);
    });

    expect(invalidate).toHaveBeenCalledWith({
      queryKey: CANDIDATE_APPLICATIONS_QUERY_KEY,
    });
    await waitFor(() => expect(result.current.isError).toBe(true));
  });
});
