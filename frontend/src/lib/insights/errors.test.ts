import { AxiosError, type AxiosResponse } from "axios";
import { describe, expect, it } from "vitest";

import { courseLinkErrorMessage } from "@/lib/insights/errors";

function refusal(status: number, error: Record<string, unknown>): AxiosError {
  return new AxiosError("request failed", "ERR_BAD_REQUEST", undefined, {}, {
    status,
    data: { error },
  } as AxiosResponse);
}

describe("courseLinkErrorMessage (skill-gap-insights 5.1 to 5.3)", () => {
  it.each(["not_https", "no_host", "has_user_info", "too_long", "malformed"])(
    "puts the %s address refusal next to the address",
    (reason) => {
      expect(
        courseLinkErrorMessage(
          refusal(422, { code: "invalid_course_url", detail: { reason } }),
        ),
      ).toEqual({ field: "url", key: `insights.courseLinks.errors.${reason}` });
    },
  );

  it("reads an address refusal without a known reason as malformed", () => {
    expect(
      courseLinkErrorMessage(refusal(422, { code: "invalid_course_url" })),
    ).toEqual({ field: "url", key: "insights.courseLinks.errors.malformed" });
  });

  it("puts an unknown skill next to the skill and a title next to the title", () => {
    expect(
      courseLinkErrorMessage(
        refusal(422, { code: "unknown_skill", field: "skill" }),
      ),
    ).toEqual({
      field: "skill",
      key: "insights.courseLinks.errors.unknownSkill",
    });
    expect(
      courseLinkErrorMessage(
        refusal(422, { code: "validation_error", field: "title" }),
      ),
    ).toEqual({ field: "title", key: "insights.courseLinks.errors.title" });
  });

  it("explains a full skill and a removed link for the whole form", () => {
    expect(
      courseLinkErrorMessage(
        refusal(409, { code: "too_many_course_links", detail: { limit: 3 } }),
      ),
    ).toEqual({
      key: "insights.courseLinks.errors.tooMany",
      values: { limit: 3 },
    });
    expect(courseLinkErrorMessage(refusal(404, { code: "not_found" }))).toEqual(
      {
        key: "insights.courseLinks.errors.notFound",
      },
    );
  });

  it("reads anything else as not saved", () => {
    const generic = { key: "insights.courseLinks.errors.generic" };
    expect(courseLinkErrorMessage(new Error("network"))).toEqual(generic);
    expect(courseLinkErrorMessage(refusal(403, { code: "forbidden" }))).toEqual(
      generic,
    );
    expect(
      courseLinkErrorMessage(
        refusal(422, { code: "validation_error", field: "skill" }),
      ),
    ).toEqual(generic);
  });
});
