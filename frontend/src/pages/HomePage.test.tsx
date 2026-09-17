import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";

import "@/i18n";
import HomePage from "./HomePage";

vi.mock("@/lib/api", () => ({
  getHealth: vi.fn().mockResolvedValue({ status: "ok" }),
}));

function renderHomePage() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <HomePage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("HomePage", () => {
  it("renders the translated title", () => {
    renderHomePage();
    expect(
      screen.getByRole("heading", { name: "Hasoub Talent Bridge" }),
    ).toBeInTheDocument();
  });

  it("shows backend status once the health check resolves", async () => {
    renderHomePage();
    expect(await screen.findByText("Backend: ok")).toBeInTheDocument();
  });

  it("switches document direction to rtl for Arabic", async () => {
    const { findByRole } = renderHomePage();
    (await findByRole("button", { name: "AR" })).click();
    expect(
      await screen.findByRole("heading", { name: "جسر المواهب حاسوب" }),
    ).toBeInTheDocument();
    expect(document.documentElement.dir).toBe("rtl");
    expect(document.documentElement.lang).toBe("ar");
  });
});
