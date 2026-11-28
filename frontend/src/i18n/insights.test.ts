import { describe, expect, it } from "vitest";

import ar from "./ar.json";
import en from "./en.json";
import he from "./he.json";

/**
 * The insights.* strings (skill-gap-insights task 5.2; requirements 2.5, 3.2, 3.3).
 *
 * Every key exists in English, Arabic and Hebrew with the same placeholders. No
 * string promises an outcome of applying (acceptance, an interview, a referral, a
 * hire), and any string about adding a skill also says to have real experience
 * with it first. The patterns are deliberately broad: a false alarm costs a
 * rewording, a missed promise misleads a Candidate.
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
  en: en.insights,
  ar: ar.insights,
  he: he.insights,
};
const LANGS = Object.keys(SCOPES) as Lang[];
const STRINGS: Record<Lang, Map<string, string>> = {
  en: new Map(entries(SCOPES.en)),
  ar: new Map(entries(SCOPES.ar)),
  he: new Map(entries(SCOPES.he)),
};
const ENGLISH_KEYS = [...STRINGS.en.keys()].sort();

/** Words that would promise what applying leads to, per language (2.5). */
const PROMISES: Record<Lang, RegExp[]> = {
  en: [
    /\baccept(ed|ance|s)?\b/i,
    /\binterview/i,
    /\brefer(ral|red|s)?\b/i,
    /\bhir(e|ed|es|ing)\b/i,
    /\bjob offers?\b/i,
    /\bguarantee/i,
    /\bget (the|a|this) job\b/i,
  ],
  ar: [
    /قبول|تُقبل|تقبل|ستُقبل|يقبلك/,
    /مقابلة|مقابلات/,
    /إحالة|توصية|ترشيح/,
    /توظيف|توظيفك|تعيين|تعيينك/,
    /عرض عمل/,
    /مضمون|ضمان|نضمن/,
  ],
  he: [
    /תתקבל|יתקבל|להתקבל|קבלה לעבודה/,
    /ראיון|ראיונות/,
    /הפני(ה|ות)|המלצה|תמליץ/,
    /העסקה|גיוס|יגייסו|תגויס/,
    /הצעת עבודה/,
    /מובטח|הבטחה|מבטיח/,
  ],
};

/** "Add" and "skill" together, and the word for experience, per language (3.2). */
const ADD_SKILL: Record<
  Lang,
  { add: RegExp; skill: RegExp; experience: RegExp }
> = {
  en: {
    add: /\badd(s|ed|ing)?\b/i,
    skill: /\bskills?\b/i,
    experience: /\bexperience\b/i,
  },
  ar: { add: /أضف|تُضف|تضيف|إضافة|أضِف/, skill: /مهار/, experience: /خبرة/ },
  he: {
    add: /להוסיף|הוסף|הוסיפו|הוספת/,
    skill: /מיומנו/,
    experience: /ניסיון/,
  },
};

function placeholders(text: string): string[] {
  return [...text.matchAll(/\{\{\s*(\w+)\s*\}\}/g)].map((m) => m[1]!).sort();
}

describe("insights i18n scope", () => {
  it.each(LANGS)("%s has exactly the English keys", (lang) => {
    expect([...STRINGS[lang].keys()].sort()).toEqual(ENGLISH_KEYS);
  });

  it.each(LANGS)("%s has a non-empty string for every key", (lang) => {
    for (const [key, text] of STRINGS[lang]) {
      expect(text.trim().length > 0, `${lang} ${key}`).toBe(true);
    }
  });

  it.each(LANGS)("%s keeps the English placeholders of every key", (lang) => {
    for (const key of ENGLISH_KEYS) {
      expect(
        placeholders(STRINGS[lang].get(key) ?? ""),
        `${lang} ${key}`,
      ).toEqual(placeholders(STRINGS.en.get(key)!));
    }
  });

  // In a right-to-left string, "https://" without isolation is shown as
  // "//:https". U+2066 (left-to-right isolate) and U+2069 (pop) keep it whole.
  it.each(["ar", "he"] as const)(
    "%s isolates every https:// as left-to-right text",
    (lang) => {
      for (const [key, text] of STRINGS[lang]) {
        const bare = text.replace(/⁦https:\/\/⁩/g, "");
        expect(bare.includes("https://"), `${lang} ${key}`).toBe(false);
      }
    },
  );

  it("has the keys the pages use", () => {
    const needed = [
      "candidate.title",
      "candidate.honesty",
      "candidate.applyAnyJob",
      "candidate.basedOn",
      "candidate.computedAt",
      "candidate.updating",
      "candidate.empty",
      "candidate.notApproved",
      "candidate.notConfirmed",
      "candidate.requiredJobs",
      "candidate.niceToHaveJobs",
      "candidate.bandLift",
      "candidate.bandLiftUnavailable",
      "candidate.bandIfShown",
      "candidate.bandIfShownUnavailable",
      "candidate.severity.required",
      "candidate.severity.nice_to_have",
      "candidate.courses",
      "admin.title",
      "admin.basedOn",
      "admin.belowThreshold",
      "admin.columns.candidatesRequiredGap",
      "admin.jobsTitle",
      "courseLinks.title",
      "courseLinks.errors.not_https",
      "courseLinks.errors.no_host",
      "courseLinks.errors.has_user_info",
      "courseLinks.errors.too_long",
      "courseLinks.errors.malformed",
      "courseLinks.errors.unknownSkill",
      "courseLinks.errors.title",
      "courseLinks.errors.tooMany",
      "courseLinks.errors.notFound",
      "courseLinks.errors.generic",
    ];
    for (const key of needed) expect(ENGLISH_KEYS).toContain(key);
  });
});

describe("insights wording (2.5, 3.2)", () => {
  it.each(LANGS)("%s never promises an outcome of applying", (lang) => {
    for (const [key, text] of STRINGS[lang]) {
      for (const pattern of PROMISES[lang]) {
        expect(
          pattern.test(text),
          `${lang} ${key}: "${text}" matches ${pattern}`,
        ).toBe(false);
      }
    }
  });

  it.each(LANGS)("%s ties adding a skill to real experience", (lang) => {
    const { add, skill, experience } = ADD_SKILL[lang];
    let mentions = 0;
    for (const [key, text] of STRINGS[lang]) {
      if (add.test(text) && skill.test(text)) {
        mentions += 1;
        expect(experience.test(text), `${lang} ${key}: "${text}"`).toBe(true);
      }
    }
    // The Candidate page says it at least once, so the rule is not vacuous.
    expect(mentions).toBeGreaterThan(0);
  });

  it.each(LANGS)("%s words the estimate as a change of band", (lang) => {
    const band = { en: /band/i, ar: /فئة/, he: /רמת ה?התאמה/ }[lang];
    for (const key of ["candidate.bandLift", "candidate.estimateNote"]) {
      expect(band.test(STRINGS[lang].get(key)!), `${lang} ${key}`).toBe(true);
    }
  });
});

describe("the wording checks catch what they are for", () => {
  it.each([
    ["en", "Learn Go and you will be hired."],
    ["en", "3 jobs would invite you to an interview."],
    ["en", "Get a referral with this skill."],
    ["ar", "تعلّم هذه المهارة لتحصل على مقابلة."],
    ["ar", "ستحصل على توظيف مضمون."],
    ["he", "עם המיומנות הזו תתקבל לעבודה."],
    ["he", "תוזמן/י לראיון."],
  ] as const)("%s flags %s", (lang, text) => {
    expect(PROMISES[lang].some((pattern) => pattern.test(text))).toBe(true);
  });

  it.each([
    ["en", "Add Go to your skills."],
    ["ar", "أضف مهارة Go إلى سيرتك."],
    ["he", "כדאי להוסיף את המיומנות Go."],
  ] as const)(
    "%s flags adding a skill without experience: %s",
    (lang, text) => {
      const { add, skill, experience } = ADD_SKILL[lang];
      expect(add.test(text) && skill.test(text) && !experience.test(text)).toBe(
        true,
      );
    },
  );
});
