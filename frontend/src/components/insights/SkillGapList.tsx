import { SkillGapRow } from "@/components/insights/SkillGapRow";
import type { SkillGap } from "@/lib/insights/insightsApi";

/**
 * The Candidate's Skill_Gaps in the server's order: most jobs requiring the
 * skill first (skill-gap-insights 1.1). The order is never changed here.
 */
export function SkillGapList({ skills }: { skills: readonly SkillGap[] }) {
  return (
    <ul data-testid="skill-gap-list" className="flex flex-col gap-3">
      {skills.map((gap) => (
        <SkillGapRow key={gap.skill} gap={gap} />
      ))}
    </ul>
  );
}
