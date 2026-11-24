/// <reference types="node" />
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { afterEach, describe, expect, it } from "vitest";

import i18n from "@/i18n";
import ar from "./ar.json";
import en from "./en.json";
import he from "./he.json";

type Tree = { [key: string]: string | Tree };

function flatten(tree: Tree, prefix = ""): Map<string, string> {
  const out = new Map<string, string>();
  for (const [key, value] of Object.entries(tree)) {
    if (typeof value === "string") out.set(`${prefix}${key}`, value);
    else for (const [k, v] of flatten(value, `${prefix}${key}.`)) out.set(k, v);
  }
  return out;
}

const LOCALES = {
  en: flatten(en),
  ar: flatten(ar as Tree),
  he: flatten(he as Tree),
};
const SRC = join(process.cwd(), "src");

function sourceFiles(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sourceFiles(path);
    return /\.(ts|tsx)$/.test(name) && !/\.test\.tsx?$/.test(name)
      ? [path]
      : [];
  });
}

afterEach(async () => {
  await i18n.changeLanguage("en");
});

describe("translations (requirements 10.11, 10.12, 13.5)", () => {
  it("has the same keys in English, Arabic and Hebrew", () => {
    const english = [...LOCALES.en.keys()].sort();
    expect([...LOCALES.ar.keys()].sort()).toEqual(english);
    expect([...LOCALES.he.keys()].sort()).toEqual(english);
    for (const locale of Object.values(LOCALES)) {
      for (const value of locale.values()) expect(value.trim()).not.toBe("");
    }
  });

  it("resolves every key literal used in the source", () => {
    const scopes = new Set(
      [...LOCALES.en.keys()].map((key) => key.split(".")[0]),
    );
    const missing: string[] = [];
    for (const file of sourceFiles(SRC)) {
      const text = readFileSync(file, "utf8");
      for (const match of text.matchAll(/\bt\(\s*"([a-zA-Z][\w.-]*)"/g)) {
        const key = match[1]!;
        if (!LOCALES.en.has(key)) missing.push(`${file}: ${key}`);
      }
      // Template keys: at least one key under the static prefix.
      for (const match of text.matchAll(/\bt\(\s*`([a-zA-Z][\w.-]*)\.\$\{/g)) {
        const prefix = `${match[1]}.`;
        if (![...LOCALES.en.keys()].some((key) => key.startsWith(prefix))) {
          missing.push(`${file}: ${prefix}*`);
        }
      }
      // Keys passed as string literals to fields named *Key / labelKey.
      for (const match of text.matchAll(
        /\b\w*Key:\s*"([a-zA-Z][\w-]*\.[\w.-]+)"/g,
      )) {
        const key = match[1]!;
        if (scopes.has(key.split(".")[0]) && !LOCALES.en.has(key)) {
          missing.push(`${file}: ${key}`);
        }
      }
    }
    expect(missing).toEqual([]);
  });

  it("falls back to English, never the key, for a missing translation", async () => {
    i18n.addResource("en", "translation", "zzFallbackProbe", "English text");
    await i18n.changeLanguage("ar");
    expect(i18n.t("zzFallbackProbe")).toBe("English text");
    i18n.addResource("he", "translation", "zzEmptyProbe", "");
    i18n.addResource("en", "translation", "zzEmptyProbe", "English empty");
    await i18n.changeLanguage("he");
    expect(i18n.t("zzEmptyProbe")).toBe("English empty");
  });
});

describe("typeface coverage (requirement 9.18)", () => {
  function ranges(pkg: string): [number, number][] {
    const css = readFileSync(
      join(
        process.cwd(),
        "node_modules",
        "@fontsource-variable",
        pkg,
        "index.css",
      ),
      "utf8",
    );
    const out: [number, number][] = [];
    for (const match of css.matchAll(/unicode-range:\s*([^;]+);/g)) {
      for (const part of match[1]!.split(",")) {
        const [start, end] = part.trim().replace(/^U\+/i, "").split("-");
        const from = parseInt(start!, 16);
        out.push([from, end ? parseInt(end, 16) : from]);
      }
    }
    return out;
  }

  it("covers every character of the three locale files", () => {
    const covered = [
      ...ranges("noto-sans"),
      ...ranges("noto-sans-arabic"),
      ...ranges("noto-sans-hebrew"),
    ];
    const uncovered = new Set<string>();
    for (const locale of Object.values(LOCALES)) {
      for (const value of locale.values()) {
        for (const char of value) {
          const code = char.codePointAt(0)!;
          if (code < 0x20 || char.trim() === "") continue;
          if (!covered.some(([from, to]) => code >= from && code <= to)) {
            uncovered.add(
              `U+${code.toString(16).toUpperCase().padStart(4, "0")} ${char}`,
            );
          }
        }
      }
    }
    expect([...uncovered]).toEqual([]);
  });
});
