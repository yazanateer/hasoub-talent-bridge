import { useTranslation } from "react-i18next";
import { generatePath, useLocation, useParams } from "react-router";

import { matchAppRoute, routeChain } from "@/lib/routes/access";

export interface Crumb {
  label: string;
  to?: string;
}

/**
 * The ancestors of the current route from the route table, each linking to
 * its page (requirement 8.10). The current page is not repeated: its title is
 * the level-one heading right below the trail.
 */
export function useRouteBreadcrumbs(): Crumb[] {
  const { t } = useTranslation();
  const { pathname } = useLocation();
  const params = useParams();
  const route = matchAppRoute(pathname);
  if (!route?.parent) return [];
  const ancestors = routeChain(route).slice(1).reverse();
  return ancestors.map((entry) => {
    let to: string | undefined;
    try {
      to = generatePath(entry.path, params);
    } catch {
      to = undefined;
    }
    return { label: t(entry.titleKey), to };
  });
}
