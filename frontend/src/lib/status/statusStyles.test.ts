import { afterEach, describe, expect, it } from "vitest";

import i18n from "@/i18n";
import { APPLICATION_STATUSES } from "@/lib/applications/schemas";
import { LIFECYCLE_STATES } from "@/lib/candidates/candidatesApi";
import { PARSE_STATUSES } from "@/lib/cv/cvApi";
import { JOB_STATUSES } from "@/lib/jobs/jobsApi";
import { BANDS } from "@/lib/matching/matchingApi";
import { APPROVAL_STATES } from "@/lib/referrers/referrersApi";
import { MEETING_STATUSES } from "@/lib/scheduling/schedulingApi";
import {
  STATUS_STYLES,
  type StatusKind,
  type StatusStyle,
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
