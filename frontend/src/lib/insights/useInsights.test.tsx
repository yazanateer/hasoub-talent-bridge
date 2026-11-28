import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import i18n from "@/i18n";
import * as insightsApi from "@/lib/insights/insightsApi";
import {
  useCommunityInsights,
  useCourseLinks,
  useCreateCourseLink,
  useJobsForSkill,
  useOwnInsights,
  useRemoveCourseLink,
  useUpdateCourseLink,
} from "@/lib/insights/useInsights";

vi.mock("@/lib/insights/insightsApi", async (importOriginal) => ({
  ...(await importOriginal<typeof insightsApi>()),
  fetchOwnInsights: vi.fn(),
  fetchCommunityInsights: vi.fn(),
  fetchJobsForSkill: vi.fn(),
  fetchCourseLinks: vi.fn(),
  createCourseLink: vi.fn(),
  updateCourseLink: vi.fn(),
  removeCourseLink: vi.fn(),
}));
const api = vi.mocked(insightsApi);

const LINK = {
  id: "link-1",
  skill: "go",
  title: "Go",
  url: "https://example.org/go",
};

function setup() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const invalidate = vi.spyOn(queryClient, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>
  );
  return { invalidate, wrapper };
}

beforeEach(async () => {
  await i18n.changeLanguage("en");
});

afterEach(() => vi.resetAllMocks());

describe("useOwnInsights", () => {
  it("asks in the interface language and again when it changes", async () => {
    api.fetchOwnInsights.mockResolvedValue({
      status: "ok",
      skills: [],
      open_jobs: 2,
      computed_at: null,
      updating: false,
    });
    const { wrapper } = setup();
    const { result } = renderHook(() => useOwnInsights(), { wrapper });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(api.fetchOwnInsights).toHaveBeenLastCalledWith("en");

    await act(async () => {
      await i18n.changeLanguage("ar");
    });
    await waitFor(() =>
      expect(api.fetchOwnInsights).toHaveBeenLastCalledWith("ar"),
    );
  });

  it.each([["not_approved"], ["cv_not_confirmed"]] as const)(
    "passes the %s state on as data, not as an error",
    async (status) => {
      api.fetchOwnInsights.mockResolvedValue({ status });
      const { wrapper } = setup();
      const { result } = renderHook(() => useOwnInsights(), { wrapper });

      await waitFor(() => expect(result.current.isSuccess).toBe(true));
      expect(result.current.data).toEqual({ status });
    },
  );
});

describe("useCommunityInsights", () => {
  it("asks in the interface language", async () => {
    await i18n.changeLanguage("he");
    api.fetchCommunityInsights.mockResolvedValue({
      skills: [],
      open_jobs: 0,
      eligible_candidates: 0,
      computed_at: null,
      updating: false,
      small_group_threshold: 5,
    });
    const { wrapper } = setup();
    const { result } = renderHook(() => useCommunityInsights(), { wrapper });

    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(api.fetchCommunityInsights).toHaveBeenCalledWith("he");
  });
});

describe("useJobsForSkill", () => {
  it("waits until a skill is chosen", async () => {
    api.fetchJobsForSkill.mockResolvedValue([]);
    const { wrapper } = setup();
    const { result, rerender } = renderHook(
      ({ skill }: { skill: string | null }) => useJobsForSkill(skill),
      { wrapper, initialProps: { skill: null as string | null } },
    );

    expect(result.current.fetchStatus).toBe("idle");
    expect(api.fetchJobsForSkill).not.toHaveBeenCalled();

    rerender({ skill: "ci/cd" });
    await waitFor(() => expect(result.current.isSuccess).toBe(true));
    expect(api.fetchJobsForSkill).toHaveBeenCalledWith("ci/cd");
  });
});

describe("course links", () => {
  it("are listed", async () => {
    api.fetchCourseLinks.mockResolvedValue([LINK]);
    const { wrapper } = setup();
    const { result } = renderHook(() => useCourseLinks(), { wrapper });

    await waitFor(() => expect(result.current.data).toEqual([LINK]));
  });

  it("every change reloads every insights view", async () => {
    api.createCourseLink.mockResolvedValue(LINK);
    api.updateCourseLink.mockResolvedValue(LINK);
    api.removeCourseLink.mockResolvedValue(undefined);
    const { invalidate, wrapper } = setup();
    const create = renderHook(() => useCreateCourseLink(), { wrapper });
    const update = renderHook(() => useUpdateCourseLink(), { wrapper });
    const remove = renderHook(() => useRemoveCourseLink(), { wrapper });
    const input = { skill: "go", title: "Go", url: LINK.url };
    const change = { title: "Go 2", url: LINK.url };

    await act(async () => {
      await create.result.current.mutateAsync(input);
      await update.result.current.mutateAsync({ id: "link-1", update: change });
      await remove.result.current.mutateAsync("link-1");
    });

    expect(api.createCourseLink).toHaveBeenCalledWith(input);
    expect(api.updateCourseLink).toHaveBeenCalledWith("link-1", change);
    expect(api.removeCourseLink).toHaveBeenCalledWith("link-1");
    expect(invalidate).toHaveBeenCalledTimes(3);
    for (const call of invalidate.mock.calls) {
      expect(call[0]).toEqual({ queryKey: ["insights"] });
    }
  });

  it("a refusal stays on error and reloads nothing", async () => {
    const refused = new Error("refused");
    api.createCourseLink.mockRejectedValue(refused);
    const { invalidate, wrapper } = setup();
    const { result } = renderHook(() => useCreateCourseLink(), { wrapper });

    await act(async () => {
      await result.current
        .mutateAsync({ skill: "go", title: "Go", url: "http://x" })
        .catch(() => undefined);
    });

    await waitFor(() => expect(result.current.error).toBe(refused));
    expect(invalidate).not.toHaveBeenCalled();
  });
});
