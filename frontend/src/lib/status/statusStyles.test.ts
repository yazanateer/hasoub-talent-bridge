import { afterEach, describe, expect, it } from "vitest";

import i18n from "@/i18n";
import { APPLICATION_STATUSES } from "@/lib/applications/schemas";
import { LIFECYCLE_STATES } from "@/lib/candidates/candidatesApi";
import { PARSE_STATUSES } from "@/lib/cv/cvApi";
import { JOB_STATUSES } from "@/lib/jobs/jobsApi";
import { BANDS } from "@/lib/matching/matchingApi";
import { REFERRAL_STATUSES } from "@/lib/referrals/schemas";
import { APPROVAL_STATES } from "@/lib/referrers/referrersApi";
import { MEETING_STATUSES } from "@/lib/scheduling/schedulingApi";
import {
  STATUS_STYLES,
  type Emphasis,
  type StatusKind,
  type StatusStyle,
  statusClasses,
  statusLabelKey,
} from "@/lib/status/statusStyles";

const ENUMS: Record<StatusKind, readonly string[]> = {
  lifecycle: LIFECYCLE_STATES,
  job: JOB_STATUSES,
  application: APPLICATION_STATUSES,
  referrer: APPROVAL_STATES,
  meeting: MEETING_STATUSES,
  cv: PARSE_STATUSES,
  band: BANDS,
  referral: REFERRAL_STATUSES,
};

afterEach(async () => {
  await i18n.changeLanguage("en");
});

describe("status map (requirements 9.6, 10.10)", () => {
  it.each(Object.keys(ENUMS) as StatusKind[])(
    "%s maps every value to a distinct style",
    (kind) => {
      const map = STATUS_STYLES[kind] as Record<string, StatusStyle>;
      expect(Object.keys(map).sort()).toEqual([...ENUMS[kind]].sort());
      const triples = ENUMS[kind].map((value) => {
        const style = map[value]!;
        return `${style.tone}|${style.emphasis}|${style.icon.displayName ?? String(style.icon)}`;
      });
      expect(new Set(triples).size).toBe(triples.length);
    },
  );

  it("never shows a band in the danger tone (a band is not a verdict)", () => {
    for (const band of BANDS) {
      expect(STATUS_STYLES.band[band].tone).not.toBe("danger");
    }
  });

  it("resolves every label in all three languages", async () => {
    for (const language of ["en", "ar", "he"]) {
      await i18n.changeLanguage(language);
      for (const kind of Object.keys(ENUMS) as StatusKind[]) {
        for (const value of ENUMS[kind]) {
          const key = statusLabelKey(kind, value as never);
          expect(i18n.exists(key, { lng: language, fallbackLng: [] })).toBe(
            true,
          );
          expect(i18n.t(key)).not.toBe(key);
        }
      }
    }
  });
});

describe("positive tone (brand-theme 5.2, design amendment 1)", () => {
  // Good outcomes and live things: green, never the coral accent.
  const POSITIVE: [StatusKind, string][] = [
    ["lifecycle", "Placed"],
    ["job", "Open"],
    ["application", "Offer"],
    ["application", "Hired"],
    ["referrer", "Approved"],
    ["meeting", "Confirmed"],
    ["cv", "Confirmed"],
    ["band", "Recommended"],
    ["referral", "Referred"],
  ];
  // Still in motion and may need the user: they keep the accent.
  const IN_MOTION: [StatusKind, string][] = [
    ["lifecycle", "Under_Review"],
    ["lifecycle", "One_on_One_Scheduled"],
    ["application", "Submitted"],
    ["application", "Interviewing"],
    ["cv", "Parsed"],
    ["referral", "Sent_To_Referrer"],
  ];
  const style = (kind: StatusKind, value: string): StatusStyle =>
    (STATUS_STYLES[kind] as Record<string, StatusStyle>)[value]!;

  it.each(POSITIVE)("%s %s uses the positive tone", (kind, value) => {
    expect(style(kind, value).tone).toBe("positive");
  });

  it.each(IN_MOTION)("%s %s keeps the accent tone", (kind, value) => {
    expect(style(kind, value).tone).toBe("accent");
  });

  it("uses the positive tone for exactly those values", () => {
    const positive = (Object.keys(STATUS_STYLES) as StatusKind[]).flatMap(
      (kind) =>
        Object.entries(STATUS_STYLES[kind] as Record<string, StatusStyle>)
          .filter(([, s]) => s.tone === "positive")
          .map(([value]) => `${kind}:${value}`),
    );
    expect(positive.sort()).toEqual(
      POSITIVE.map(([kind, value]) => `${kind}:${value}`).sort(),
    );
  });

  it.each([
    ["solid", "bg-positive text-positive-foreground"],
    ["soft", "bg-positive-soft text-positive-soft-foreground"],
    ["outline", "border-positive bg-card text-positive-soft-foreground"],
    ["dashed", "border-dashed border-positive text-positive-soft-foreground"],
  ] as [Emphasis, string][])(
    "returns the positive classes for the %s emphasis",
    (emphasis, classes) => {
      expect(
        statusClasses({
          tone: "positive",
          emphasis,
          icon: style("job", "Open").icon,
        }),
      ).toBe(classes);
    },
  );
});
