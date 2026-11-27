import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import i18n from "@/i18n";
import ar from "@/i18n/ar.json";
import en from "@/i18n/en.json";
import he from "@/i18n/he.json";

import { BrandBand } from "./BrandBand";

afterEach(async () => {
  await act(() => i18n.changeLanguage("en"));
});

describe("BrandBand", () => {
  it.each([
    ["en", en],
    ["ar", ar],
    ["he", he],
  ] as const)(
    "shows the product name and the tagline in %s",
    async (language, messages) => {
      await act(() => i18n.changeLanguage(language));
      render(<BrandBand />);
      expect(screen.getByText(messages.app.title)).toBeInTheDocument();
      expect(screen.getByText(messages.app.tagline)).toBeInTheDocument();
    },
  );

  it("contains no heading element and no landmark", () => {
    const { container } = render(<BrandBand />);
    expect(screen.queryAllByRole("heading")).toHaveLength(0);
    expect(container.querySelector("[role]")).toBeNull();
    expect(
      container.querySelector("header, nav, main, aside, section, footer"),
    ).toBeNull();
  });

  it("shows the English tagline when the selected language has none", async () => {
    const original = he.app.tagline;
    i18n.addResource("he", "translation", "app.tagline", "");
    try {
      await act(() => i18n.changeLanguage("he"));
      render(<BrandBand />);
      expect(screen.getByText(en.app.tagline)).toBeInTheDocument();
    } finally {
      i18n.addResource("he", "translation", "app.tagline", original);
    }
  });
});
