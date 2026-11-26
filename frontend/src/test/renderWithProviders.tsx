import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { type InitialEntry, MemoryRouter } from "react-router";

import { ToastProvider } from "@/components/patterns/Toast";

/** `initialPath` may carry router state, as a page navigated to with state would. */
export function renderWithProviders(
  ui: ReactElement,
  initialPath: InitialEntry = "/",
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return {
    queryClient,
    ...render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[initialPath]}>
          <ToastProvider>{ui}</ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  };
}
