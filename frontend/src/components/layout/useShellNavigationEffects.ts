import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";
import { useLocation } from "react-router";

import { MAIN_CONTENT_ID } from "@/components/layout/SkipLink";
import { useTitleOverride } from "@/components/layout/documentTitleContext";
import { matchAppRoute } from "@/lib/routes/access";

const HASH_WAIT_MS = 3_000;

/**
 * Per navigation: sets the tab title ("page · Platform", requirement 5.12),
 * moves focus to the content area without scrolling, and scrolls to a hash
 * target once it renders (the declarative router does not).
 */
export function useShellNavigationEffects(titleKeyFallback?: string): void {
  const { t, i18n } = useTranslation();
  const location = useLocation();
  const override = useTitleOverride();
  const route = matchAppRoute(location.pathname);
  const titleKey = route?.titleKey ?? titleKeyFallback;

  useEffect(() => {
    const page = override ?? (titleKey ? t(titleKey) : undefined);
    const platform = t("app.title");
    document.title = page ? `${page} · ${platform}` : platform;
  }, [override, titleKey, t, i18n.language]);

  const previous = useRef<string | null>(null);
  useEffect(() => {
    const key = location.pathname + location.search;
    const isFirst = previous.current === null;
    const changed = previous.current !== key;
    previous.current = key;
    const hash = decodeURIComponent(location.hash.replace(/^#/, ""));
    if (hash) {
      const started = Date.now();
      let frame = 0;
      const seek = () => {
        const target = document.getElementById(hash);
        if (target) {
          target.scrollIntoView?.({ block: "start" });
          return;
        }
        if (Date.now() - started < HASH_WAIT_MS) {
          frame = window.requestAnimationFrame(seek);
        }
      };
      seek();
      return () => window.cancelAnimationFrame(frame);
    }
    if (!isFirst && changed) {
      document.getElementById(MAIN_CONTENT_ID)?.focus({ preventScroll: true });
    }
    return undefined;
  }, [location.pathname, location.search, location.hash]);
}
