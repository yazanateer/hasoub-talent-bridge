import { matchRoutes } from "react-router";

import type { Role } from "@/lib/auth/authApi";
import {
  ADMIN_HOME_PATH,
  type AppRoute,
  ROLE_HOME_PATH,
  ROUTES,
  routeByPath,
} from "@/lib/routes/routes";

export { ROLE_HOME_PATH };

const MATCHABLE = ROUTES.map((route) => ({ path: route.path, route }));

function pathnameOf(location: string): string {
  const end = location.search(/[?#]/);
  return end === -1 ? location : location.slice(0, end);
}

/** The route table entry an address resolves to, if any (no prefix matching). */
export function matchAppRoute(location: string): AppRoute | undefined {
  const matches = matchRoutes(MATCHABLE, pathnameOf(location));
  return matches?.[matches.length - 1]?.route.route;
}

/** Whether a signed-in Role may open the address (requirements 5.14, 8.12). */
export function canAccess(role: Role, location: string): boolean {
  const route = matchAppRoute(location);
  if (!route || route.access === "public") return false;
  return route.access === "any" || route.access.includes(role);
}

export function landingPath(role: Role): string {
  return role === "HL_Admin" ? ADMIN_HOME_PATH : ROLE_HOME_PATH;
}

/** The route followed by its ancestors, nearest first. */
export function routeChain(route: AppRoute): AppRoute[] {
  const chain: AppRoute[] = [route];
  let parent = route.parent ? routeByPath(route.parent) : undefined;
  while (parent && !chain.includes(parent)) {
    chain.push(parent);
    parent = parent.parent ? routeByPath(parent.parent) : undefined;
  }
  return chain;
}

/**
 * The navigation entry marked current for an address: the route's own `navId`,
 * else the nearest ancestor's (requirements 5.11, 8.7).
 */
export function currentNavId(
  location: string,
  role?: Role,
): string | undefined {
  const route = matchAppRoute(location);
  if (!route) return undefined;
  const navId = routeChain(route).find((entry) => entry.navId)?.navId;
  // `/home` is shared by Candidate and Referrer; its entry id is per Role.
  if (navId === "home") {
    return role === "Referrer" ? "referrer.home" : "candidate.home";
  }
  return navId;
}
