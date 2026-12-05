import { screen } from "@testing-library/react";
import { Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import "@/i18n";
import { RouteGuard } from "@/components/RouteGuard";
import type { Account, Role } from "@/lib/auth/authApi";
import { clearSession, setTokens } from "@/lib/auth/sessionStore";
import { NAV_BY_ROLE } from "@/lib/nav/navConfig";
import {
  ADMIN_REFERRAL_ROUTE,
  ADMIN_REFERRALS_PATH,
  CANDIDATE_REFERRAL_ROUTE,
  CANDIDATE_REFERRALS_PATH,
  REFERRER_REFERRAL_ROUTE,
  REFERRER_REFERRALS_PATH,
} from "@/lib/referrals/paths";
import { canAccess } from "@/lib/routes/access";
import { routeByPath } from "@/lib/routes/routes";
import { renderWithProviders } from "@/test/renderWithProviders";

const fetchMe = vi.fn<() => Promise<Account>>();
vi.mock("@/lib/auth/authApi", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/auth/authApi")>()),
  fetchMe: () => fetchMe(),
}));

const PAGES: [Role, string, string][] = [
  ["Candidate", CANDIDATE_REFERRALS_PATH, CANDIDATE_REFERRAL_ROUTE],
  ["HL_Admin", ADMIN_REFERRALS_PATH, ADMIN_REFERRAL_ROUTE],
  ["Referrer", REFERRER_REFERRALS_PATH, REFERRER_REFERRAL_ROUTE],
];
const ROLES: Role[] = ["Candidate", "HL_Admin", "Referrer"];

afterEach(() => {
  clearSession();
  fetchMe.mockReset();
});

describe("referral routes and navigation (12.15)", () => {
  it.each(PAGES)("%s owns %s and its detail route", (role, list, detail) => {
    expect(routeByPath(list)?.access).toEqual([role]);
    expect(routeByPath(detail)?.access).toEqual([role]);
    expect(routeByPath(detail)?.parent).toBe(list);
    for (const other of ROLES) {
      const concrete = detail.replace(":requestId", "ref-1");
      expect(canAccess(other, list)).toBe(other === role);
      expect(canAccess(other, concrete)).toBe(other === role);
    }
  });

  it.each(PAGES)("only the %s navigation lists %s", (role, list) => {
    for (const other of ROLES) {
      const targets = NAV_BY_ROLE[other].map((entry) => entry.to);
      expect(targets.includes(list)).toBe(other === role);
    }
  });

  it.each(
    PAGES.flatMap(([role, list]) =>
      ROLES.map((caller) => [caller, role, list] as const),
    ),
  )(
    "a %s opening the %s page sees it only if permitted",
    async (caller, role, list) => {
      setTokens({ accessToken: "t", refreshToken: null });
      fetchMe.mockResolvedValue({
        id: "acc-1",
        email: "user@hasoub.org",
        role: caller,
        account_state: "Active",
        created_at: "2026-10-17T00:00:00Z",
      });
      renderWithProviders(
        <Routes>
          <Route element={<RouteGuard roles={[role]} />}>
            <Route path={list} element={<p>referral page content</p>} />
          </Route>
        </Routes>,
        list,
      );
      if (caller === role) {
        expect(
          await screen.findByText("referral page content"),
        ).toBeInTheDocument();
      } else {
        expect(
          await screen.findByRole("heading", { name: "Not authorized" }),
        ).toBeInTheDocument();
        expect(
          screen.queryByText("referral page content"),
        ).not.toBeInTheDocument();
      }
    },
  );
});
