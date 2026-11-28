import { describe, expect, it } from "vitest";

import type { CommunitySkill, Count } from "@/lib/insights/insightsApi";
import { sortCommunitySkills } from "@/lib/insights/sort";

const shown = (value: number): Count => ({ value, below_threshold: false });
const hidden: Count = { value: null, below_threshold: true };

function skill(
  name: string,
  requiredGap: Count,
  extra: Partial<CommunitySkill> = {},
): CommunitySkill {
  return {
    skill: name,
    label: name,
    jobs_required: 1,
    jobs_nice_to_have: 0,
    candidates_required_gap: requiredGap,
    candidates_any_gap: shown(0),
    candidates_have: shown(0),
    ...extra,
  };
}

const names = (skills: CommunitySkill[]) => skills.map((s) => s.skill);

describe("sortCommunitySkills (skill-gap-insights 4.2, 4.4)", () => {
  it("puts exact counts highest first, then hidden ones, then zero", () => {
    const skills = [
      skill("zero", shown(0)),
      skill("hidden", hidden),
      skill("five", shown(5)),
      skill("twelve", shown(12)),
    ];

    expect(
      names(sortCommunitySkills(skills, "candidates_required_gap", 5)),
    ).toEqual(["twelve", "five", "hidden", "zero"]);
  });

  it("keeps hidden counts in the server's order, whatever their value was", () => {
    const skills = [skill("b", hidden), skill("a", hidden), skill("c", hidden)];

    expect(
      names(sortCommunitySkills(skills, "candidates_required_gap", 5)),
    ).toEqual(["b", "a", "c"]);
  });

  it("sorts by any count, job counts included", () => {
    const skills = [
      skill("few", shown(9), { jobs_required: 1, candidates_have: shown(7) }),
      skill("many", shown(6), { jobs_required: 4, candidates_have: hidden }),
    ];

    expect(names(sortCommunitySkills(skills, "jobs_required", 5))).toEqual([
      "many",
      "few",
    ]);
    expect(names(sortCommunitySkills(skills, "candidates_have", 5))).toEqual([
      "few",
      "many",
    ]);
  });

  it("does not change the list it was given", () => {
    const skills = [skill("low", shown(5)), skill("high", shown(8))];

    sortCommunitySkills(skills, "candidates_required_gap", 5);

    expect(names(skills)).toEqual(["low", "high"]);
  });
});
