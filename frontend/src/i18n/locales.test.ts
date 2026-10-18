import { describe, expect, it } from "vitest";

import ar from "./ar.json";
import en from "./en.json";
import he from "./he.json";

type Tree = { [key: string]: string | Tree };

function keys(tree: Tree, prefix = ""): string[] {
  return Object.entries(tree).flatMap(([key, value]) =>
    typeof value === "string"
      ? [`${prefix}${key}`]
      : keys(value, `${prefix}${key}.`),
  );
}

describe("locale files", () => {
  const english = keys(en).sort();

  it.each([
    ["ar", ar],
    ["he", he],
  ])("%s has exactly the English keys", (_, locale) => {
    expect(keys(locale as Tree).sort()).toEqual(english);
  });

  it("has every auth string in all three languages", () => {
    for (const scope of [
      "signIn",
      "notAuthorized",
      "account",
      "roles",
      "common",
    ]) {
      expect(english.some((key) => key.startsWith(`${scope}.`))).toBe(true);
    }
    for (const locale of [ar, he]) {
      for (const key of english) {
        const value = key
          .split(".")
          .reduce<string | Tree | undefined>(
            (node, part) => (typeof node === "object" ? node[part] : undefined),
            locale as Tree,
          );
        expect(typeof value === "string" && value.length > 0).toBe(true);
      }
    }
  });
});
