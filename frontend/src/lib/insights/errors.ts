import { courseLinkErrorOf } from "@/lib/insights/insightsApi";

export type CourseLinkField = "skill" | "title" | "url";

/** Where a refused course link change is explained, and in which words. */
export interface CourseLinkErrorMessage {
  /** The field the refusal belongs to; absent for a form-level message. */
  field?: CourseLinkField;
  key: string;
  values?: Record<string, number>;
}

const GENERIC: CourseLinkErrorMessage = {
  key: "insights.courseLinks.errors.generic",
};

/**
 * The i18n key of a course link refusal (skill-gap-insights 5.1 to 5.3): an
 * address refused with its reason, an unknown skill and a title next to their
 * field; a full skill or a link that no longer exists for the whole form.
 * Anything else reads as "not saved, try again".
 */
export function courseLinkErrorMessage(error: unknown): CourseLinkErrorMessage {
  const refusal = courseLinkErrorOf(error);
  if (!refusal) return GENERIC;
  switch (refusal.code) {
    case "invalid_course_url":
      return {
        field: "url",
        key: `insights.courseLinks.errors.${refusal.reason ?? "malformed"}`,
      };
    case "unknown_skill":
      return {
        field: "skill",
        key: "insights.courseLinks.errors.unknownSkill",
      };
    case "validation_error":
      if (refusal.field === "title") {
        return { field: "title", key: "insights.courseLinks.errors.title" };
      }
      return GENERIC;
    case "too_many_course_links":
      return {
        key: "insights.courseLinks.errors.tooMany",
        values: { limit: refusal.limit ?? 3 },
      };
    case "not_found":
      return { key: "insights.courseLinks.errors.notFound" };
    default:
      return GENERIC;
  }
}
