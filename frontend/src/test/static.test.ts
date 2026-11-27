/// <reference types="node" />
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { describe, expect, it } from "vitest";

const ROOT = process.cwd();
const SRC = join(ROOT, "src");

/** A path relative to `frontend/` with forward slashes, on every platform. */
function rel(file: string): string {
  return relative(ROOT, file).split(sep).join("/");
}

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return files(path);
    return /\.(ts|tsx)$/.test(name) && !/\.test\.tsx?$/.test(name)
      ? [path]
      : [];
  });
}

describe("one level-one heading per page (requirement 10.7)", () => {
  // The only components that render a page's <h1>; HomePage is the public
  // landing hero (design.md 3.3, amended).
  const ALLOWED = new Set([
    "src/components/layout/PageHeader.tsx",
    "src/components/layout/AuthCard.tsx",
    "src/pages/NotFoundPage.tsx",
    "src/pages/HomePage.tsx",
  ]);

  it("renders <h1> only from the shared header components", () => {
    const offenders = files(SRC)
      .filter((file) => /<h1[\s>]/.test(readFileSync(file, "utf8")))
      .map(rel)
      .filter((file) => !ALLOWED.has(file));
    expect(offenders).toEqual([]);
  });

  it("renders no <main> outside the two layouts", () => {
    const offenders = files(SRC)
      .filter((file) => /<main[\s>]/.test(readFileSync(file, "utf8")))
      .map(rel)
      .filter(
        (file) =>
          file !== "src/components/layout/AppShell.tsx" &&
          file !== "src/components/layout/PublicLayout.tsx",
      );
    expect(offenders).toEqual([]);
  });
});

describe("frontend configuration (requirement 12.1)", () => {
  it("documents every VITE_ setting the source reads", () => {
    const documented = new Set(
      readFileSync(join(ROOT, ".env.example"), "utf8")
        .split("\n")
        .filter((line) => /^VITE_[A-Z_]+=/.test(line))
        .map((line) => line.split("=")[0]),
    );
    const used = new Set<string>();
    for (const file of files(SRC)) {
      for (const match of readFileSync(file, "utf8").matchAll(
        /import\.meta\.env\.(VITE_[A-Z_]+)/g,
      )) {
        used.add(match[1]!);
      }
    }
    for (const name of used) expect(documented.has(name), name).toBe(true);
  });
});

// --- contrast of the colour tokens (requirements 10.2, 10.3) -------------------

type Rgb = [number, number, number];

function tokens(): Map<string, string> {
  const css = readFileSync(join(SRC, "index.css"), "utf8");
  const root = css.slice(
    css.indexOf(":root {"),
    css.indexOf("}", css.indexOf(":root {")),
  );
  return new Map(
    [...root.matchAll(/--([\w-]+):\s*(oklch\([^)]*\))/g)].map((m) => [
      m[1]!,
      m[2]!,
    ]),
  );
}

function oklchToRgb(value: string): Rgb {
  const [l, c, h] = value
    .replace(/oklch\(|\)/g, "")
    .trim()
    .split(/\s+/)
    .map(Number) as [number, number, number];
  const a = c * Math.cos((h * Math.PI) / 180);
  const b = c * Math.sin((h * Math.PI) / 180);
  const l_ = (l + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m_ = (l - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s_ = (l - 0.0894841775 * a - 1.291485548 * b) ** 3;
  const linear: Rgb = [
    4.0767416621 * l_ - 3.3077115913 * m_ + 0.2309699292 * s_,
    -1.2684380046 * l_ + 2.6097574011 * m_ - 0.3413193965 * s_,
    -0.0041960863 * l_ - 0.7034186147 * m_ + 1.707614701 * s_,
  ];
  return linear.map((x) => Math.min(1, Math.max(0, x))) as Rgb;
}

function luminance([r, g, b]: Rgb): number {
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function toLinear(srgb: number): number {
  return srgb <= 0.04045 ? srgb / 12.92 : ((srgb + 0.055) / 1.055) ** 2.4;
}

function toSrgb(lin: number): number {
  return lin <= 0.0031308 ? lin * 12.92 : 1.055 * lin ** (1 / 2.4) - 0.055;
}

/** `top` at `alpha` over `bottom`, blended in sRGB as browsers do. */
function over(top: Rgb, alpha: number, bottom: Rgb): Rgb {
  return top.map((t, i) =>
    toLinear(alpha * toSrgb(t) + (1 - alpha) * toSrgb(bottom[i]!)),
  ) as Rgb;
}

function ratio(x: Rgb, y: Rgb): number {
  const [hi, lo] = [luminance(x), luminance(y)].sort((p, q) => q - p);
  return (hi! + 0.05) / (lo! + 0.05);
}

describe("colour contrast of the theme tokens (requirements 10.2, 10.3)", () => {
  const t = tokens();
  const c = (name: string): Rgb => {
    const value = t.get(name);
    if (!value) throw new Error(`missing token --${name}`);
    return oklchToRgb(value);
  };
  const white: Rgb = [1, 1, 1];

  const TEXT: [string, Rgb, Rgb][] = [
    ["foreground on background", c("foreground"), c("background")],
    ["foreground on card", c("foreground"), c("card")],
    ["foreground on muted", c("foreground"), c("muted")],
    ["muted-foreground on background", c("muted-foreground"), c("background")],
    ["muted-foreground on card", c("muted-foreground"), c("card")],
    ["muted-foreground on muted", c("muted-foreground"), c("muted")],
    ["primary-foreground on primary", c("primary-foreground"), c("primary")],
    ["brand-foreground on brand", c("brand-foreground"), c("brand")],
    ["brand link on card", c("brand"), c("card")],
    ["brand link on background", c("brand"), c("background")],
    [
      "brand-soft-foreground on brand-soft",
      c("brand-soft-foreground"),
      c("brand-soft"),
    ],
    ["brand-soft-foreground on card", c("brand-soft-foreground"), c("card")],
    ["destructive on card", c("destructive"), c("card")],
    ["destructive on background", c("destructive"), c("background")],
    [
      "destructive on its 10% tint",
      c("destructive"),
      over(c("destructive"), 0.1, c("card")),
    ],
    ["white on destructive", white, c("destructive")],
    // brand-theme 2.1: the accent on every surface it is placed on.
    ["brand link on muted", c("brand"), c("muted")],
    ["brand on brand-soft", c("brand"), c("brand-soft")],
    [
      "brand-foreground on brand at 90% (button hover)",
      c("brand-foreground"),
      over(c("brand"), 0.9, c("card")),
    ],
    ["destructive on muted", c("destructive"), c("muted")],
    // brand-theme 5.1 (amendment 1): the positive tone.
    [
      "positive-foreground on positive",
      c("positive-foreground"),
      c("positive"),
    ],
    ["positive on card", c("positive"), c("card")],
    ["positive on background", c("positive"), c("background")],
    [
      "positive-soft-foreground on positive-soft",
      c("positive-soft-foreground"),
      c("positive-soft"),
    ],
    [
      "positive-soft-foreground on card",
      c("positive-soft-foreground"),
      c("card"),
    ],
    [
      "positive-soft-foreground on muted",
      c("positive-soft-foreground"),
      c("muted"),
    ],
  ];

  it.each(TEXT)("text: %s is at least 4.5:1", (_, fg, bg) => {
    expect(ratio(fg, bg)).toBeGreaterThanOrEqual(4.5);
  });

  const BOUNDARIES: [string, Rgb, Rgb][] = [
    ["input border on card", c("input"), c("card")],
    ["input border on background", c("input"), c("background")],
    ["focus ring on card", c("ring"), c("card")],
    ["focus ring on background", c("ring"), c("background")],
  ];

  it.each(BOUNDARIES)("boundary: %s is at least 3:1", (_, fg, bg) => {
    expect(ratio(fg, bg)).toBeGreaterThanOrEqual(3);
  });

  // brand-theme 1.5: destructive must not read as the accent. Both are reds,
  // so they are kept apart by lightness.
  it("destructive and brand differ in oklch lightness by at least 0.08", () => {
    const lightness = (name: string): number => {
      const value = t.get(name);
      if (!value) throw new Error(`missing token --${name}`);
      return Number(
        value
          .replace(/oklch\(|\)/g, "")
          .trim()
          .split(/\s+/)[0],
      );
    };
    expect(
      Math.abs(lightness("brand") - lightness("destructive")),
    ).toBeGreaterThanOrEqual(0.08);
  });

  // brand-theme 5.1: the green must not drift back toward either red.
  it.each(["brand", "destructive"])(
    "positive is at least 90 degrees of oklch hue from %s",
    (other) => {
      const hue = (name: string): number => {
        const value = t.get(name);
        if (!value) throw new Error(`missing token --${name}`);
        return Number(
          value
            .replace(/oklch\(|\)/g, "")
            .trim()
            .split(/\s+/)[2],
        );
      };
      const distance = Math.abs(hue("positive") - hue(other)) % 360;
      expect(Math.min(distance, 360 - distance)).toBeGreaterThanOrEqual(90);
    },
  );
});

// --- colour literals live only in the Token_File (brand-theme 1.2, 1.6) -------

describe("colour literals (brand-theme requirements 1.2, 1.6)", () => {
  // Every colour comes from a token in src/index.css. Tests and test helpers
  // may hold literals; the brand mark and favicon are assets, not source.
  const LITERAL = /#[0-9a-fA-F]{3,8}\b|\brgba?\(|\bhsla?\(|\boklch\(/;

  function sources(dir: string): string[] {
    return readdirSync(dir).flatMap((name) => {
      const path = join(dir, name);
      if (statSync(path).isDirectory()) {
        return path === join(SRC, "test") ? [] : sources(path);
      }
      return /\.(ts|tsx|css)$/.test(name) && !/\.test\.tsx?$/.test(name)
        ? [path]
        : [];
    });
  }

  it("finds no colour literal outside src/index.css", () => {
    const offenders = sources(SRC)
      .filter((file) => file !== join(SRC, "index.css"))
      .flatMap((file) =>
        readFileSync(file, "utf8")
          .split("\n")
          .flatMap((line, index) =>
            LITERAL.test(line)
              ? [`${rel(file)}:${index + 1}: ${line.trim()}`]
              : [],
          ),
      );
    expect(offenders).toEqual([]);
  });
});
