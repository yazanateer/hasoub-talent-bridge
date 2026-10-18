import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import { RouteGuard } from "@/components/RouteGuard";
import type { Account } from "@/lib/auth/authApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();

vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));

function account(role: Account["role"]): Account {
  return {
    id: "acc-1",
    email: "user@hasoub.org",
    role,
    account_state: "Active",
    created_at: "2026-10-17T00:00:00Z",
  };
}

function renderRoutes(path: string) {
  return renderWithProviders(
    <Routes>
      <Route path="/sign-in" element={<p>sign-in view</p>} />
      <Route element={<RouteGuard />}>
        <Route path="/account" element={<p>account content</p>} />
      </Route>
      <Route element={<RouteGuard roles={["HL_Admin"]} />}>
        <Route path="/admin" element={<p>admin content</p>} />
      </Route>
    </Routes>,
    path,
  );
}

describe("RouteGuard", () => {
  afterEach(() => {
    clearSession();
    fetchMe.mockReset();
  });

  it("redirects to sign-in when there is no session", async () => {
    renderRoutes("/account");
    expect(await screen.findByText("sign-in view")).toBeInTheDocument();
    expect(screen.queryByText("account content")).not.toBeInTheDocument();
    expect(fetchMe).not.toHaveBeenCalled();
  });

  it("renders protected content for a permitted role", async () => {
    setTokens({ accessToken: "t", refreshToken: null });
    fetchMe.mockResolvedValue(account("HL_Admin"));
    renderRoutes("/admin");
    expect(await screen.findByText("admin content")).toBeInTheDocument();
  });

  it("shows not-authorized and hides content for a disallowed role", async () => {
    setTokens({ accessToken: "t", refreshToken: null });
    fetchMe.mockResolvedValue(account("Candidate"));
    renderRoutes("/admin");
    expect(
      await screen.findByRole("heading", { name: "Not authorized" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("admin content")).not.toBeInTheDocument();
  });

  it("lets any signed-in role through a guard without roles", async () => {
    setTokens({ accessToken: "t", refreshToken: null });
    fetchMe.mockResolvedValue(account("Referrer"));
    renderRoutes("/account");
    expect(await screen.findByText("account content")).toBeInTheDocument();
  });
});
