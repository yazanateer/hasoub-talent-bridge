import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { Button } from "@/components/ui/button";
import { useJobsForSkill } from "@/lib/insights/useInsights";
import { adminJobPath } from "@/lib/jobs/paths";

interface SkillJobListProps {
  skill: string;
  label: string;
  onClose: () => void;
}

/** The Open_Jobs that ask for one skill, each linking to the job (skill-gap-insights 4.5). */
export function SkillJobList({ skill, label, onClose }: SkillJobListProps) {
  const { t } = useTranslation();
  const jobs = useJobsForSkill(skill);
  return (
    <Panel
      testId="skill-jobs"
      title={t("insights.admin.jobsTitle", { skill: label })}
      actions={
        <Button type="button" variant="outline" onClick={onClose}>
          {t("insights.admin.hideJobs", { skill: label })}
        </Button>
      }
    >
      {jobs.isPending ? (
        <LoadingState />
      ) : jobs.isError ? (
        <ErrorState
          message={t("matching.errors.generic")}
          onRetry={() => void jobs.refetch()}
        />
      ) : jobs.data.length === 0 ? (
        <p className="text-muted-foreground text-sm">
          {t("insights.admin.noJobs")}
        </p>
      ) : (
        <ul className="flex flex-col">
          {jobs.data.map((job) => (
            <li
              key={job.job_id}
              className="flex flex-wrap items-baseline gap-x-2 gap-y-1 border-b py-2 last:border-b-0"
            >
              <Link
                to={adminJobPath(job.job_id)}
                className="text-brand focus-visible:ring-ring/50 rounded-sm font-medium underline-offset-4 hover:underline focus-visible:ring-3 focus-visible:outline-none"
              >
                <BidiText>{job.title}</BidiText>
              </Link>
              <BidiText className="text-muted-foreground text-sm">
                {job.company_name}
              </BidiText>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
