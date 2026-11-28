import { z } from "zod";

/** The server's limits (skill-gap-insights 5.1, 5.3); the server checks them again. */
export const COURSE_TITLE_MAX = 120;
export const COURSE_URL_MAX = 2048;
export const MAX_LINKS_PER_SKILL = 3;

const title = z
  .string()
  .trim()
  .min(1, "insights.courseLinks.errors.title")
  .max(COURSE_TITLE_MAX, "insights.courseLinks.errors.title");

/**
 * The address must start with https://; anything finer (host, user info) is
 * the server's to judge, and its reason is shown as it comes back.
 */
const url = z
  .string()
  .trim()
  .min(1, "insights.courseLinks.errors.urlRequired")
  .max(COURSE_URL_MAX, "insights.courseLinks.errors.too_long")
  .refine(
    (value) => value.toLowerCase().startsWith("https://"),
    "insights.courseLinks.errors.not_https",
  );

/** A new course link. Messages are i18n keys. */
export const courseLinkCreateSchema = z.object({
  skill: z.string().trim().min(1, "insights.courseLinks.errors.skillRequired"),
  title,
  url,
});
export type CourseLinkCreateValues = z.infer<typeof courseLinkCreateSchema>;

/** A changed course link: the skill does not change. */
export const courseLinkUpdateSchema = z.object({ title, url });
export type CourseLinkUpdateValues = z.infer<typeof courseLinkUpdateSchema>;
