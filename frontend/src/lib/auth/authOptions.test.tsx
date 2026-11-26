import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useAuthOptions } from "@/lib/auth/authOptions";

const fetchAuthOptions = vi.hoisted(() => vi.fn());

vi.mock("@/lib/auth/googleApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/googleApi")>()),
  fetchAuthOptions: () => fetchAuthOptions(),
}));

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient();
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}

describe("useAuthOptions (google-sign-in 1.1 to 1.4)", () => {
  afterEach(() => vi.clearAllMocks());

  it("offers Google when the service says it is on", async () => {
    fetchAuthOptions.mockResolvedValue({ google: true });
    const { result } = renderHook(() => useAuthOptions(), { wrapper });

    expect(result.current.google).toBe(false); // not before the answer
    await waitFor(() => expect(result.current.google).toBe(true));
  });

  it("does not offer Google when it is off", async () => {
    fetchAuthOptions.mockResolvedValue({ google: false });
    const { result } = renderHook(() => useAuthOptions(), { wrapper });

    await waitFor(() => expect(fetchAuthOptions).toHaveBeenCalledTimes(1));
    expect(result.current.google).toBe(false);
  });

  it("does not offer Google when the question fails, and asks only once", async () => {
    fetchAuthOptions.mockRejectedValue(new Error("down"));
    const { result } = renderHook(() => useAuthOptions(), { wrapper });

    await waitFor(() => expect(fetchAuthOptions).toHaveBeenCalledTimes(1));
    expect(result.current.google).toBe(false);
  });
});
