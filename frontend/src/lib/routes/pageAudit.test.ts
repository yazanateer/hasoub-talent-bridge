/// <reference types="node" />
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

import { NAV_BY_ROLE } from "@/lib/nav/navConfig";
import { ROUTES } from "@/lib/routes/routes";

const DESIGN = join(
  process.cwd(),
  "..",
  ".kiro",
  "specs",
  "ui-integration-and-demo-readiness",
  "design.md",
);
const TOKENS = new Set(["public", "menu:account", "redirect"]);
// Rendered by App outside the table: the catch-all not-found route.
const EXTRA_ROUTES = new Set(["*"]);

interface AuditRow {
  route: string;
  reachedVia: string;
}

function auditRows(): AuditRow[] {
  const text = readFileSync(DESIGN, "utf8");
  const start = text.indexOf("<!-- page-audit:start -->");
  const end = text.indexOf("<!-- page-audit:end -->");
  expect(start).toBeGreaterThan(-1);
  expect(end).toBeGreaterThan(start);
  return text
    .slice(start, end)
    .split("\n")
    .filter((line) => line.startsWith("| `"))
    .map((line) => {
      const cells = line.split("|").map((cell) => cell.trim());
      return {
        route: cells[1]!.replaceAll("`", ""),
        reachedVia: cells[4]!.replaceAll("`", ""),
      };
    });
}

describe("Page_Audit consistency (requirements 11.1, 11.3, 11.4, 11.6, 13.8)", () => {
  const rows = auditRows();
  const audited = new Map(rows.map((row) => [row.route, row]));
  const routes = new Map(ROUTES.map((route) => [route.path, route]));
  const navTargets = new Map(
    Object.values(NAV_BY_ROLE)
      .flat()
      .map((entry) => [entry.id, entry.to]),
  );

  it("lists every route exactly once", () => {
    const missing = [...routes.keys()].filter((path) => !audited.has(path));
    expect(missing, "routes without an audit row").toEqual([]);
    const duplicates = rows
      .map((row) => row.route)
      .filter((route, index, all) => all.indexOf(route) !== index);
    expect(duplicates).toEqual([]);
  });

  it("has no row for a route that does not exist", () => {
    const orphans = rows
      .map((row) => row.route)
      .filter((route) => !routes.has(route) && !EXTRA_ROUTES.has(route));
    expect(orphans, "audit rows without a route").toEqual([]);
  });

  it("reaches every page through a navigation entry, a parent or a known token", () => {
    const problems: string[] = [];
    for (const row of rows) {
      const via = row.reachedVia;
      if (TOKENS.has(via)) continue;
      if (via.startsWith("nav:")) {
        const target = navTargets.get(via.slice(4));
        if (target !== row.route) {
          problems.push(`${row.route}: ${via} does not lead to this route`);
        }
      } else if (via.startsWith("parent:")) {
        const parent = via.slice(7);
        if (!routes.has(parent))
          problems.push(`${row.route}: unknown parent ${parent}`);
        else if (routes.get(row.route)?.parent !== parent) {
          problems.push(`${row.route}: route table parent is not ${parent}`);
        }
      } else {
        problems.push(`${row.route}: unrecognised "Reached via" ${via}`);
      }
    }
    expect(problems).toEqual([]);
  });

  it("includes the matching, ranking and search pages", () => {
    for (const path of [
      "/candidate/matches",
      "/admin/jobs/:jobId/ranking",
      "/admin/search",
    ]) {
      expect(audited.has(path)).toBe(true);
    }
  });
});
