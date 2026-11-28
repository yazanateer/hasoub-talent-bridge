import { useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { BidiText } from "@/components/BidiText";
import { type Column, DataTable } from "@/components/patterns/DataTable";
import type { CommunitySkill, Count } from "@/lib/insights/insightsApi";
import {
  SORT_KEYS,
  type SortKey,
  sortCommunitySkills,
} from "@/lib/insights/sort";

const SORT_LABEL: Record<SortKey, string> = {
  candidates_required_gap: "insights.admin.columns.candidatesRequiredGap",
  candidates_any_gap: "insights.admin.columns.candidatesAnyGap",
  candidates_have: "insights.admin.columns.candidatesHave",
  jobs_required: "insights.admin.columns.jobsRequired",
  jobs_nice_to_have: "insights.admin.columns.jobsNiceToHave",
};

interface CommunitySkillTableProps {
  skills: readonly CommunitySkill[];
  threshold: number;
  /** The skill whose jobs are listed, if any. */
  selectedSkill: string | null;
  onSelectSkill: (skill: string | null) => void;
}

/**
 * Community_Insights as a table: counts per skill, sortable by any count
 * (skill-gap-insights 4.1, 4.2). A Candidate count under the threshold reads
 * "under N" (4.4); only the job counts open the jobs behind them (4.5), and no
 * Candidate count can be selected (4.3).
 */
export function CommunitySkillTable({
  skills,
  threshold,
  selectedSkill,
  onSelectSkill,
}: CommunitySkillTableProps) {
  const { t } = useTranslation();
  const sortId = useId();
  const [sortKey, setSortKey] = useState<SortKey>("candidates_required_gap");
  const rows = sortCommunitySkills(skills, sortKey, threshold);

  const candidateCount = (count: Count) =>
    count.below_threshold || count.value === null ? (
      <span data-testid="below-threshold">
        {t("insights.admin.belowThreshold", { threshold })}
      </span>
    ) : (
      count.value
    );

  const jobCount = (skill: CommunitySkill, count: number) => {
    const open = selectedSkill === skill.skill;
    return (
      <button
        type="button"
        aria-pressed={open}
        onClick={() => onSelectSkill(open ? null : skill.skill)}
        className="text-brand focus-visible:ring-ring/50 rounded-sm font-medium tabular-nums underline-offset-4 hover:underline focus-visible:ring-3 focus-visible:outline-none"
      >
        {count}
        <span className="sr-only">
          {" "}
          {open
            ? t("insights.admin.hideJobs", { skill: skill.label })
            : t("insights.admin.showJobs", { skill: skill.label })}
        </span>
      </button>
    );
  };

  const columns: Column<CommunitySkill>[] = [
    {
      id: "skill",
      header: t("insights.admin.columns.skill"),
      cell: (skill) => (
        <BidiText className="font-medium">{skill.label}</BidiText>
      ),
    },
    {
      id: "jobs_required",
      header: t("insights.admin.columns.jobsRequired"),
      cell: (skill) => jobCount(skill, skill.jobs_required),
    },
    {
      id: "jobs_nice_to_have",
      header: t("insights.admin.columns.jobsNiceToHave"),
      cell: (skill) => jobCount(skill, skill.jobs_nice_to_have),
    },
    {
      id: "candidates_required_gap",
      header: t("insights.admin.columns.candidatesRequiredGap"),
      cell: (skill) => candidateCount(skill.candidates_required_gap),
    },
    {
      id: "candidates_any_gap",
      header: t("insights.admin.columns.candidatesAnyGap"),
      cell: (skill) => candidateCount(skill.candidates_any_gap),
    },
    {
      id: "candidates_have",
      header: t("insights.admin.columns.candidatesHave"),
      cell: (skill) => candidateCount(skill.candidates_have),
    },
  ];

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <label htmlFor={sortId} className="font-medium">
          {t("insights.admin.sortBy")}
        </label>
        <select
          id={sortId}
          value={sortKey}
          onChange={(event) => setSortKey(event.target.value as SortKey)}
          className="border-input bg-background focus-visible:ring-ring/50 h-9 rounded-lg border px-3 focus-visible:ring-3 focus-visible:outline-none"
        >
          {SORT_KEYS.map((key) => (
            <option key={key} value={key}>
              {t(SORT_LABEL[key])}
            </option>
          ))}
        </select>
      </div>
      <p className="text-muted-foreground text-sm">
        {t("insights.admin.belowThresholdHint", { max: threshold - 1 })}
      </p>
      <DataTable
        columns={columns}
        rows={rows}
        rowKey={(skill) => skill.skill}
        caption={t("insights.admin.tableTitle")}
        testId="community-skill-table"
        rowTestId="community-skill-row"
      />
    </div>
  );
}
