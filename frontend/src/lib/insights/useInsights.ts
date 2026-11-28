import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import {
  type CourseLinkInput,
  type CourseLinkUpdate,
  createCourseLink,
  fetchCommunityInsights,
  fetchCourseLinks,
  fetchJobsForSkill,
  fetchOwnInsights,
  removeCourseLink,
  updateCourseLink,
} from "@/lib/insights/insightsApi";

export const INSIGHTS_QUERY_KEY = ["insights"] as const;
export const OWN_INSIGHTS_QUERY_KEY = ["insights", "me"] as const;
export const COMMUNITY_INSIGHTS_QUERY_KEY = [
  "insights",
  "admin",
  "skills",
] as const;
export const COURSE_LINKS_QUERY_KEY = [
  "insights",
  "admin",
  "course-links",
] as const;

const jobsForSkillKey = (skill: string) =>
  ["insights", "admin", "skill-jobs", skill] as const;

// Candidate. The request carries the interface language, so skill names come
// back in it; switching language fetches them again.

export function useOwnInsights() {
  const { i18n } = useTranslation();
  const lang = i18n.language;
  return useQuery({
    queryKey: [...OWN_INSIGHTS_QUERY_KEY, lang],
    queryFn: () => fetchOwnInsights(lang),
    retry: false,
  });
}

// HL_Admin.

export function useCommunityInsights() {
  const { i18n } = useTranslation();
  const lang = i18n.language;
  return useQuery({
    queryKey: [...COMMUNITY_INSIGHTS_QUERY_KEY, lang],
    queryFn: () => fetchCommunityInsights(lang),
    retry: false,
  });
}

/** The Open_Jobs behind a skill, fetched when the admin opens that skill. */
export function useJobsForSkill(skill: string | null) {
  return useQuery({
    queryKey: jobsForSkillKey(skill ?? ""),
    queryFn: () => fetchJobsForSkill(skill ?? ""),
    enabled: Boolean(skill),
    retry: false,
  });
}

export function useCourseLinks() {
  return useQuery({
    queryKey: COURSE_LINKS_QUERY_KEY,
    queryFn: fetchCourseLinks,
    retry: false,
  });
}

/**
 * A change to the course links reloads them, and every insights view that
 * shows them. A refusal is left on `error`; read it with `courseLinkErrorOf`.
 */
function useCourseLinkMutation<Variables, Result>(
  mutationFn: (variables: Variables) => Promise<Result>,
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn,
    onSuccess: () =>
      queryClient.invalidateQueries({ queryKey: INSIGHTS_QUERY_KEY }),
  });
}

export function useCreateCourseLink() {
  return useCourseLinkMutation((input: CourseLinkInput) =>
    createCourseLink(input),
  );
}

export interface UpdateCourseLinkVariables {
  id: string;
  update: CourseLinkUpdate;
}

export function useUpdateCourseLink() {
  return useCourseLinkMutation(({ id, update }: UpdateCourseLinkVariables) =>
    updateCourseLink(id, update),
  );
}

export function useRemoveCourseLink() {
  return useCourseLinkMutation((id: string) => removeCourseLink(id));
}
