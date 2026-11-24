import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import i18n, { LANGUAGE_STORAGE_KEY, readStoredLanguage } from "@/i18n";
import { LanguageSwitcher } from "@/components/layout/LanguageSwitcher";

afterEach(async () => {
  window.localStorage.clear();
  await act(() => i18n.changeLanguage("en"));
});

describe("direction and persistence (requirements 5.4-5.6, 13.6)", () => {
  it.each([
    ["en", "ltr"],
    ["ar", "rtl"],
    ["he", "rtl"],
  ] as const)("sets lang=%s and dir=%s", async (language, dir) => {
    await act(() => i18n.changeLanguage(language));
    expect(document.documentElement.lang).toBe(language);
    expect(document.documentElement.dir).toBe(dir);
  });

  it("stores the choice made in the switcher", async () => {
    render(<LanguageSwitcher />);
    await act(async () =>
      screen.getByRole("button", { name: "עברית" }).click(),
    );
    expect(window.localStorage.getItem(LANGUAGE_STORAGE_KEY)).toBe("he");
    expect(screen.getByRole("button", { name: "עברית" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  it("reads a stored choice before the first render, else English", async () => {
    expect(readStoredLanguage()).toBe("en");
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, "ar");
    expect(readStoredLanguage()).toBe("ar");
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, "fr");
    expect(readStoredLanguage()).toBe("en");

    // A fresh module load applies the stored language during init.
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, "he");
    vi.resetModules();
    const fresh = await import("@/i18n");
    expect(fresh.default.language).toBe("he");
    expect(document.documentElement.dir).toBe("rtl");
  });
});
