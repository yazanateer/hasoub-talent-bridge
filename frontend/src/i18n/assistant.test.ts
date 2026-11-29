import { describe, expect, it } from "vitest";

import { ROLES } from "@/lib/auth/authApi";

import ar from "./ar.json";
import en from "./en.json";
import he from "./he.json";

/**
 * The assistant.* strings (ai-help-assistant task 5.2; requirements 1.7, 7.2).
 *
 * Every key exists in English, Arabic and Hebrew with the same placeholders;
 * each Role has one to four example Questions; every error key the panel can
 * show exists; and every Source_Link label the ai-matching-service sends has a
 * string.
 */

type Tree = { [key: string]: string | Tree };
type Lang = "en" | "ar" | "he";

function entries(tree: Tree, prefix = ""): [string, string][] {
  return Object.entries(tree).flatMap(([key, value]) =>
    typeof value === "string"
      ? [[`${prefix}${key}`, value] as [string, string]]
      : entries(value, `${prefix}${key}.`),
  );
}

const SCOPES: Record<Lang, Tree> = {
  en: en.assistant,
  ar: ar.assistant,
  he: he.assistant,
};
const STRINGS = Object.fromEntries(
  Object.entries(SCOPES).map(([lang, tree]) => [lang, new Map(entries(tree))]),
) as Record<Lang, Map<string, string>>;

const placeholders = (text: string) =>
  [...text.matchAll(/\{\{(\w+)\}\}/g)].map((match) => match[1]).sort();

/**
 * The label keys of ai-matching-service: assistant.sources.<name> for each entry
 * of app/services/assistant/context.py ROUTES, admin_candidates, the three pages
 * named by {{name}} and the generic "page" (app/services/assistant/service.py,
 * link_for). Adding a route there means adding its string here.
 */
const FIXED_SOURCES = [
  "home",
  "candidate_register",
  "candidate_profile",
  "candidate_cv",
  "candidate_file",
  "candidate_scheduling",
  "candidate_jobs",
  "candidate_applications",
  "candidate_matches",
  "candidate_threads",
  "referrer_profile",
  "referrer_jobs",
  "referrer_threads",
  "admin_home",
  "admin_new_registrations",
  "admin_review",
  "admin_referrers",
  "admin_scheduling",
  "admin_jobs",
  "admin_applications",
  "admin_candidates",
  "page",
];
const NAMED_SOURCES = ["candidate_job", "admin_candidate", "admin_job_ranking"];

/** The keys lib/assistant/errors.ts returns, and the panel's limit fallback. */
const ERROR_KEYS = [
  "empty",
  "tooLong",
  "limitReached",
  "limitReachedTomorrow",
  "disabled",
  "unavailable",
];

describe("assistant strings (ai-help-assistant 5.2)", () => {
  it("has the same keys and placeholders in every language", () => {
    const english = [...STRINGS.en.keys()].sort();
    for (const lang of ["ar", "he"] as const) {
      expect([...STRINGS[lang].keys()].sort()).toEqual(english);
      for (const key of english) {
        expect(placeholders(STRINGS[lang].get(key)!), `${lang} ${key}`).toEqual(
          placeholders(STRINGS.en.get(key)!),
        );
      }
    }
  });

  it.each(["en", "ar", "he"] as const)(
    "%s has no empty string and no em dash",
    (lang) => {
      for (const [key, text] of STRINGS[lang]) {
        expect(text.trim(), key).not.toBe("");
        expect(text.includes("—"), key).toBe(false);
      }
    },
  );

  it.each(ROLES)("has one to four example Questions for %s", (role) => {
    const examples = [...STRINGS.en.keys()].filter((key) =>
      key.startsWith(`examples.${role}.`),
    );
    expect(examples.length).toBeGreaterThanOrEqual(1);
    expect(examples.length).toBeLessThanOrEqual(4);
  });

  it("has every error message the panel can show", () => {
    for (const key of ERROR_KEYS) {
      expect(STRINGS.en.has(`errors.${key}`), key).toBe(true);
    }
    expect(placeholders(STRINGS.en.get("errors.limitReached")!)).toEqual([
      "time",
    ]);
  });

  it("labels every source link the service sends, naming the named pages", () => {
    for (const name of FIXED_SOURCES) {
      expect(
        placeholders(STRINGS.en.get(`sources.${name}`) ?? "!"),
        name,
      ).toEqual([]);
    }
    for (const name of NAMED_SOURCES) {
      expect(
        placeholders(STRINGS.en.get(`sources.${name}`) ?? ""),
        name,
      ).toEqual(["name"]);
    }
    const sources = [...STRINGS.en.keys()].filter((key) =>
      key.startsWith("sources."),
    );
    expect(sources.sort()).toEqual(
      [...FIXED_SOURCES, ...NAMED_SOURCES].map((n) => `sources.${n}`).sort(),
    );
  });

  it("counts characters and remaining Questions with their numbers", () => {
    expect(placeholders(STRINGS.en.get("counter")!)).toEqual(["count", "max"]);
    expect(placeholders(STRINGS.en.get("remaining")!)).toEqual(["count"]);
  });
});
