import { describe, expect, it } from "vitest";

import { APPLICATION_STATUSES } from "@/lib/applications/schemas";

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

function value(tree: Tree, key: string): string | Tree | undefined {
  return key
    .split(".")
    .reduce<string | Tree | undefined>(
      (node, part) => (typeof node === "object" ? node[part] : undefined),
      tree,
    );
}

const LOCALES: [string, Tree][] = [
  ["en", en.applications],
  ["ar", ar.applications],
  ["he", he.applications],
];
const english = keys(en.applications).sort();

describe("applications i18n scope (applications-external-flow 14.9)", () => {
  it.each(LOCALES)("%s has exactly the English keys", (_, scope) => {
    expect(keys(scope).sort()).toEqual(english);
  });

  it.each(LOCALES)("%s has a non-empty string for every key", (_, scope) => {
    for (const key of english) {
      const text = value(scope, key);
      expect(typeof text === "string" && text.trim().length > 0, key).toBe(
        true,
      );
    }
  });

  it.each(LOCALES)("%s labels all nine statuses", (_, scope) => {
    expect(APPLICATION_STATUSES).toHaveLength(9);
    for (const status of APPLICATION_STATUSES) {
      expect(typeof value(scope, `status.${status}`)).toBe("string");
    }
  });

  it("has the keys the screens use", () => {
    for (const key of [
      "apply",
      "applying",
      "iSubmitted",
      "reactivate",
      "empty",
      "detailsUnavailable",
      "override.confirmTitle",
      "override.confirmBody",
      "override.confirm",
      "override.cancel",
      "timeline.title",
      "filters.status",
      "filters.job",
      "filters.needsAttention",
      "errors.jobNotOpen",
      "errors.applyNotAvailable",
      "errors.transitionNotPermitted",
      "errors.notFound",
      "errors.dependencyUnavailable",
      "errors.generic",
    ]) {
      expect(english).toContain(key);
    }
  });

  it("keeps the interpolation placeholders in every language", () => {
    for (const [, scope] of LOCALES) {
      const body = value(scope, "override.confirmBody") as string;
      expect(body).toContain("{{from}}");
      expect(body).toContain("{{to}}");
      expect(value(scope, "admin.activeCount") as string).toContain(
        "{{total}}",
      );
    }
  });

  it("translates Arabic and Hebrew rather than copying English", () => {
    for (const [name, scope] of LOCALES.slice(1)) {
      const same = english.filter(
        (key) => value(scope, key) === value(en.applications, key),
      );
      expect(same, `${name} copies English for: ${same.join(", ")}`).toEqual(
        [],
      );
    }
  });
});
