import { isAxiosError } from "axios";

import { api } from "@/lib/api";
import type {
  Band,
  JobSummary,
  NotConfirmed,
} from "@/lib/matching/matchingApi";

/** ai-matching-service behind the single public API origin. */
const AI = "/ai";

export type Severity = "required" | "nice_to_have";

/** JobLiftOut: one Open_Job behind a Skill_Gap, with the Candidate's own score. */
export interface JobLift {
  job: JobSummary;
  severity: Severity;
  score: number;
  band: Band;
  /** The Band with this one skill shown in practice; null when not available. */
  band_if_shown: Band | null;
}

/** CourseLinkOut: a HasoubLabs course or workshop for a skill. */
export interface CourseLink {
  id: string;
  skill: string;
  title: string;
  url: string;
}

/** SkillGapOut. */
export interface SkillGap {
  /** Canonical token, or the name as the Job wrote it. */
  skill: string;
  /** Display name in the request language. */
  label: string;
  required_jobs: number;
  nice_to_have_jobs: number;
  /** Jobs whose Band would rise; null when any Job has no estimate. */
  band_lift: number | null;
  jobs: JobLift[];
  course_links: CourseLink[];
}

/** SkillInsightsSelf: the Candidate's own Skill_Insights. */
export interface SkillInsights {
  status: "ok";
  /** Empty means no missing skills. */
  skills: SkillGap[];
  open_jobs: number;
  computed_at: string | null;
  updating: boolean;
}

/** NotApprovedOut: the Candidate is not Approved_Active yet. */
export interface NotApproved {
  status: "not_approved";
}

export type OwnInsights = SkillInsights | NotConfirmed | NotApproved;

/** CountOut: a Candidate count; below the threshold it has no value. */
export interface Count {
  value: number | null;
  below_threshold: boolean;
}

/** CommunitySkillOut. */
export interface CommunitySkill {
  skill: string;
  label: string;
  jobs_required: number;
  jobs_nice_to_have: number;
  candidates_required_gap: Count;
  candidates_any_gap: Count;
  candidates_have: Count;
}

/** CommunityInsightsOut. */
export interface CommunityInsights {
  skills: CommunitySkill[];
  open_jobs: number;
  eligible_candidates: number;
  computed_at: string | null;
  /** A refresh is queued or running. */
  updating: boolean;
  small_group_threshold: number;
}

/** CourseLinkIn. */
export interface CourseLinkInput {
  skill: string;
  title: string;
  url: string;
}

/** CourseLinkUpdateIn: the skill of a link does not change. */
export interface CourseLinkUpdate {
  title: string;
  url: string;
}

export function isNotApproved(value: unknown): value is NotApproved {
  return (
    typeof value === "object" &&
    value !== null &&
    !Array.isArray(value) &&
    (value as { status?: unknown }).status === "not_approved"
  );
}

// Candidate (own record only).

/** The Candidate's own Skill_Insights; `lang` names the skills in that language. */
export async function fetchOwnInsights(lang: string): Promise<OwnInsights> {
  const { data } = await api.get<OwnInsights>(`${AI}/insights/me`, {
    params: { lang },
  });
  return data;
}

// HL_Admin.

export async function fetchCommunityInsights(
  lang: string,
): Promise<CommunityInsights> {
  const { data } = await api.get<CommunityInsights>(
    `${AI}/admin/insights/skills`,
    { params: { lang } },
  );
  return data;
}

/** The Open_Jobs asking for a skill. The token may hold `/` or `#` (`ci/cd`, `c#`). */
export async function fetchJobsForSkill(skill: string): Promise<JobSummary[]> {
  const { data } = await api.get<JobSummary[]>(
    `${AI}/admin/insights/skills/${encodeURIComponent(skill)}/jobs`,
  );
  return data;
}

export async function fetchCourseLinks(): Promise<CourseLink[]> {
  const { data } = await api.get<CourseLink[]>(
    `${AI}/admin/insights/course-links`,
  );
  return data;
}

export async function createCourseLink(
  input: CourseLinkInput,
): Promise<CourseLink> {
  const { data } = await api.post<CourseLink>(
    `${AI}/admin/insights/course-links`,
    input,
  );
  return data;
}

export async function updateCourseLink(
  id: string,
  update: CourseLinkUpdate,
): Promise<CourseLink> {
  const { data } = await api.put<CourseLink>(
    `${AI}/admin/insights/course-links/${id}`,
    update,
  );
  return data;
}

export async function removeCourseLink(id: string): Promise<void> {
  await api.delete(`${AI}/admin/insights/course-links/${id}`);
}

// Errors.

/** Why a course address was refused (`detail.reason` of `invalid_course_url`). */
export const COURSE_URL_REASONS = [
  "not_https",
  "no_host",
  "has_user_info",
  "too_long",
  "malformed",
] as const;
export type CourseUrlReason = (typeof COURSE_URL_REASONS)[number];

export interface CourseLinkError {
  code: string;
  field?: string;
  /** Set for `invalid_course_url`. */
  reason?: CourseUrlReason;
  /** Set for `too_many_course_links`. */
  limit?: number;
}

interface ErrorEnvelope {
  error?: {
    code?: unknown;
    field?: unknown;
    detail?: { reason?: unknown; limit?: unknown };
  };
}

/**
 * The refusal of a course link change, read from the error envelope:
 * `invalid_course_url` (with the reason), `unknown_skill`, `validation_error`
 * (with the field), `too_many_course_links` (with the limit) or `not_found`.
 * Undefined for anything that is not such an answer.
 */
export function courseLinkErrorOf(error: unknown): CourseLinkError | undefined {
  if (!isAxiosError(error)) return undefined;
  const body = error.response?.data as ErrorEnvelope | undefined;
  const envelope =
    typeof body === "object" && body !== null ? body.error : undefined;
  if (typeof envelope?.code !== "string") return undefined;
  const result: CourseLinkError = { code: envelope.code };
  if (typeof envelope.field === "string") result.field = envelope.field;
  const reason = envelope.detail?.reason;
  if ((COURSE_URL_REASONS as readonly unknown[]).includes(reason)) {
    result.reason = reason as CourseUrlReason;
  }
  const limit = envelope.detail?.limit;
  if (typeof limit === "number") result.limit = limit;
  return result;
}
