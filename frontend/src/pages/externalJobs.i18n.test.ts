/// <reference types="node" />
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import ar from "@/i18n/ar.json";
import en from "@/i18n/en.json";
import he from "@/i18n/he.json";

type Tree = { [key: string]: string | Tree };

function entries(tree: Tree, prefix = ""): [string, string][] {
  return Object.entries(tree).flatMap(([key, value]) =>
    typeof value === "string"
      ? [[`${prefix}${key}`, value] as [string, string]]
      : entries(value, `${prefix}${key}.`),
  );
}

const SRC = join(process.cwd(), "src");
/** Every file of the external-job-feed UI (task 20.1). */
const FEED_FILES = [
  ...readdirSync(join(SRC, "pages"))
    .filter((name) => /^AdminExternal.*Page\.tsx$/.test(name))
    .map((name) => join(SRC, "pages", name)),
  ...readdirSync(join(SRC, "components", "externalJobs"))
    .filter((name) => name.endsWith(".tsx") && !name.endsWith(".test.tsx"))
    .map((name) => join(SRC, "components", "externalJobs", name)),
];

describe("external-job-feed strings (20.1, Requirement 25.1)", () => {
  const english = new Map(
    entries((en as unknown as Tree).externalJobs as Tree),
  );

  it("covers the five pages and the feed components", () => {
    expect(FEED_FILES.filter((f) => f.includes("pages"))).toHaveLength(5);
    expect(FEED_FILES.length).toBeGreaterThan(10);
  });

  it.each([
    ["ar", ar],
    ["he", he],
  ])("%s has every externalJobs key, each non-empty", (_, locale) => {
    const translated = new Map(
      entries((locale as unknown as Tree).externalJobs as Tree),
    );
    expect([...translated.keys()].sort()).toEqual([...english.keys()].sort());
    for (const [key, value] of translated) {
      expect(value.trim(), key).not.toBe("");
    }
  });

  it("has an English entry for every static key the feed UI uses", () => {
    const missing: string[] = [];
    for (const file of FEED_FILES) {
      const source = readFileSync(file, "utf8");
      for (const [, key] of source.matchAll(/"externalJobs\.([\w.-]+)"/g)) {
        if (!english.has(key!)) missing.push(`${file}: ${key}`);
      }
    }
    expect(missing).toEqual([]);
  });

  it.each(FEED_FILES.map((f) => [f.slice(SRC.length + 1), f]))(
    "%s hard-codes no display string",
    (_, file) => {
      const source = readFileSync(file, "utf8");
      // Text directly between JSX tags: after a tag's ">" (not "=>"), before
      // the next tag, with no code characters in it.
      const text = [
        ...source.matchAll(
          /(?<![=-])>([^<>{}\n]*[A-Za-z\u0590-\u06FF]{2,}[^<>{}\n]*)<\/?[A-Za-z]/g,
        ),
      ]
        .map((m) => m[1]!.trim())
        .filter((t) => t && !/[&|?:$;=()[\]]/.test(t));
      // Literal accessible names, placeholders, titles and alt text.
      const attributes = [
        ...source.matchAll(
          /(aria-label|placeholder|title|alt)="([^"]*[A-Za-z][^"]*)"/g,
        ),
      ].map((m) => m[0]);
      expect([...text, ...attributes]).toEqual([]);
    },
  );
});
