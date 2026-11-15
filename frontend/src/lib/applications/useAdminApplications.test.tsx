import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as applicationsApi from "@/lib/applications/applicationsApi";
import {
  ADMIN_APPLICATIONS_QUERY_KEY,
  useAdminApplication,
  useAdminApplications,
  useOverrideStatus,
} from "@/lib/applications/useAdminApplications";
import { adminDetail, adminItem, apiError } from "@/test/applicationFixtures";

vi.mock("@/lib/applications/applicationsApi", () => ({
  fetchAdminApplications: vi.fn(),
  fetchAdminApplication: vi.fn(),
  overrideApplicationStatus: vi.fn(),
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

describe("useAdminApplications", () => {
  it("passes the filters and the cursor", async () => {
    api.fetchAdminApplications
      .mockResolvedValueOnce({
        items: [adminItem()],
        next_cursor: "c1",
        active_count: 4,
      })
      .mockResolvedValueOnce({
        items: [adminItem({ id: "app-2" })],
        next_cursor: null,
        active_count: 4,
      });
    const filters = { status: "Stale", needs_attention: true } as const;
    const { wrapper } = setup();
    const { result } = renderHook(() => useAdminApplications(filters), {
      wrapper,
    });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(api.fetchAdminApplications).toHaveBeenCalledWith(filters, null);
    // Reading data subscribes the hook to it, as a rendering component does.
    expect(result.current.data?.pages).toHaveLength(1);
    await act(async () => {
      await result.current.fetchNextPage();
    });
    expect(api.fetchAdminApplications).toHaveBeenLastCalledWith(filters, "c1");
    await waitFor(() => expect(result.current.data?.pages).toHaveLength(2));
    expect(result.current.data?.pages[0]?.active_count).toBe(4);
  });
});

describe("useAdminApplication", () => {
  it("reads one application", async () => {
    api.fetchAdminApplication.mockResolvedValue(adminDetail());
    const { wrapper } = setup();
    const { result } = renderHook(() => useAdminApplication("app-1"), {
      wrapper,
    });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(api.fetchAdminApplication).toHaveBeenCalledWith("app-1");
    expect(result.current.data?.timeline).toHaveLength(2);
  });
});

describe("useOverrideStatus", () => {
  it("replaces the detail and refreshes the lists", async () => {
    const detail = adminDetail({
      status: "Hired",
      placement_status: "Pending",
    });
    api.overrideApplicationStatus.mockResolvedValue(detail);
    const { queryClient, invalidate, wrapper } = setup();
    const { result } = renderHook(() => useOverrideStatus(), { wrapper });

    await act(async () => {
      await result.current.mutateAsync({
        applicationId: "app-1",
        status: "Hired",
      });
    });

    expect(api.overrideApplicationStatus).toHaveBeenCalledWith(
      "app-1",
      "Hired",
    );
    expect(
      queryClient.getQueryData([
        ...ADMIN_APPLICATIONS_QUERY_KEY,
        "detail",
        "app-1",
      ]),
    ).toEqual(detail);
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: [...ADMIN_APPLICATIONS_QUERY_KEY, "list"],
    });
  });

  it("refreshes the lists after a failure too", async () => {
    api.overrideApplicationStatus.mockRejectedValue(apiError(404, "not_found"));
    const { invalidate, wrapper } = setup();
    const { result } = renderHook(() => useOverrideStatus(), { wrapper });
    await act(async () => {
      await result.current
        .mutateAsync({ applicationId: "gone", status: "Hired" })
        .catch(() => undefined);
    });
    expect(invalidate).toHaveBeenCalledWith({
      queryKey: [...ADMIN_APPLICATIONS_QUERY_KEY, "list"],
    });
  });
});
