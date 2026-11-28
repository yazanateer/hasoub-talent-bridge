import type { CommunitySkill, Count } from "@/lib/insights/insightsApi";

export const SORT_KEYS = [
  "candidates_required_gap",
  "candidates_any_gap",
  "candidates_have",
  "jobs_required",
  "jobs_nice_to_have",
] as const;
export type SortKey = (typeof SORT_KEYS)[number];

/**
 * A count's place in the order: an exact count is itself, a hidden one sits
 * just below the threshold and above zero (skill-gap-insights 4.4). Hidden
 * counts tie with each other, so the order never reveals their value.
 */
function sortValue(count: Count, threshold: number): number {
  if (count.below_threshold || count.value === null) return threshold - 0.5;
  return count.value;
}

/** Highest first by one count; ties keep the server's order (4.2). */
export function sortCommunitySkills(
  skills: readonly CommunitySkill[],
  key: SortKey,
  threshold: number,
): CommunitySkill[] {
  const value = (skill: CommunitySkill): number => {
    const field = skill[key];
    return typeof field === "number" ? field : sortValue(field, threshold);
  };
  return [...skills].sort((a, b) => value(b) - value(a));
}
