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

function entries(tree: Tree, prefix = ""): [string, string][] {
  return Object.entries(tree).flatMap(([key, value]) =>
    typeof value === "string"
      ? [[`${prefix}${key}`, value] as [string, string]]
      : entries(value, `${prefix}${key}.`),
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

  // In a right-to-left string, "https://" without isolation is shown as
  // "//:https". U+2066 (left-to-right isolate) and U+2069 (pop) keep it whole.
  it.each([
    ["ar", ar],
    ["he", he],
  ])(
    "%s isolates every http:// and https:// as left-to-right text",
    (_, locale) => {
      for (const [key, text] of entries(locale as Tree)) {
        const bare = text.replace(/\u2066https?:\/\/\u2069/g, "");
        expect(/https?:\/\//.test(bare), key).toBe(false);
      }
    },
  );

  // public-job-board-cv-match 9.1 (13.1): every key a source file uses with a
  // literal t("...") exists, non-empty, in all three languages.
  it("has every literal t() key used by the app in en, ar and he", () => {
    const sources = import.meta.glob(["../**/*.ts", "../**/*.tsx"], {
      eager: true,
      query: "?raw",
      import: "default",
    }) as Record<string, string>;
    const lookup = (locale: Tree, key: string): unknown =>
      key
        .split(".")
        .reduce<unknown>(
          (node, part) =>
            typeof node === "object" && node !== null
              ? (node as Tree)[part]
              : undefined,
          locale,
        );
    const missing: string[] = [];
    for (const [file, text] of Object.entries(sources)) {
      if (/\.test\.tsx?$/.test(file)) continue;
      for (const match of text.matchAll(/\bt\(\s*["']([A-Za-z0-9_.]+)["']/g)) {
        const key = match[1] as string;
        for (const [name, locale] of [
          ["en", en],
          ["ar", ar],
          ["he", he],
        ] as const) {
          const value =
            lookup(locale as Tree, key) ?? lookup(locale as Tree, `${key}_one`);
          if (typeof value !== "string" || value.length === 0) {
            missing.push(`${name}:${key} (${file})`);
          }
        }
      }
    }
    expect(missing).toEqual([]);
  });
  it("has the dynamic next-step keys and the new feature scopes in all three", () => {
    for (const locale of [en, ar, he]) {
      const keysOf = keys(locale as Tree);
      for (const step of ["register", "cv", "scheduling", "wait"]) {
        expect(keysOf).toContain(`publicJobs.pending.nextStep.${step}.text`);
      }
      for (const scope of [
        "publicJobs.matchMyCv.",
        "publicJobs.referral.",
        "publicJobs.pending.",
        "matching.bandGuide",
      ]) {
        expect(keysOf.some((key) => key.startsWith(scope))).toBe(true);
      }
    }
  });
  it("has the referrer and jobs scopes (referrers-and-jobs)", () => {
    for (const scope of [
      "referrer.profile",
      "referrer.state",
      "referrer.queue",
      "referrer.errors",
      "jobs.fields",
      "jobs.status",
      "jobs.source",
      "jobs.employmentType",
      "jobs.seniority",
      "jobs.actions",
      "jobs.reason",
      "jobs.referralCount",
      "jobs.referrer",
      "jobs.admin",
      "jobs.candidate",
      "jobs.errors",
    ]) {
      expect(english.some((key) => key.startsWith(`${scope}.`))).toBe(true);
    }
    expect(english).toContain("jobs.referralAvailable");
    expect(english).toContain("jobs.system");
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
