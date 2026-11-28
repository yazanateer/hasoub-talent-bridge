import { ChevronDown } from "lucide-react";
import { useId, useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BandBadge } from "@/components/BandBadge";
import { BidiText } from "@/components/BidiText";
import { CourseLinkList } from "@/components/insights/CourseLinkList";
import { Button } from "@/components/ui/button";
import type { JobLift, SkillGap } from "@/lib/insights/insightsApi";
import { candidateJobPath } from "@/lib/jobs/paths";

/** One Open_Job behind a Skill_Gap: the Candidate's own score and Band, and the Band with the skill shown. */
function JobLiftItem({ lift }: { lift: JobLift }) {
  const { t } = useTranslation();
  const { job } = lift;
  return (
    <li
      data-testid="skill-gap-job"
      className="flex flex-col gap-1.5 border-b py-2 last:border-b-0"
    >
      <div className="flex flex-wrap items-baseline gap-x-2 gap-y-1">
        <Link
          to={candidateJobPath(job.job_id)}
          className="text-brand focus-visible:ring-ring/50 rounded-sm font-medium underline-offset-4 hover:underline focus-visible:ring-3 focus-visible:outline-none"
        >
          <BidiText>{job.title}</BidiText>
        </Link>
        <span className="text-muted-foreground text-sm">
          <BidiText>{job.company_name}</BidiText>
          {" · "}
          {t(`insights.candidate.severity.${lift.severity}`)}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm">
        <span className="tabular-nums">
          {t("insights.candidate.score", { score: lift.score })}
        </span>
        <BandBadge band={lift.band} />
        <span data-testid="band-if-shown">
          {lift.band_if_shown
            ? t("insights.candidate.bandIfShown", {
                band: t(`matching.bands.${lift.band_if_shown}`),
              })
            : t("insights.candidate.bandIfShownUnavailable")}
        </span>
      </div>
    </li>
  );
}

/**
 * One skill the open jobs ask for that the Candidate's profile does not show:
 * its counts as text, the Band_Lift_Estimate, and on request the jobs behind
 * them (skill-gap-insights 1.2, 1.3, 2.1, 2.2, 2.4) and its courses (5.1).
 */
export function SkillGapRow({ gap }: { gap: SkillGap }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const jobsId = useId();
  const label = <BidiText>{gap.label}</BidiText>;
  return (
    <li
      data-testid="skill-gap"
      className="bg-card wide:p-6 flex flex-col gap-3 rounded-lg border p-4"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex min-w-0 flex-col gap-1">
          <h3 className="text-base font-semibold">{label}</h3>
          <ul className="text-muted-foreground flex flex-wrap gap-x-4 gap-y-1 text-sm tabular-nums">
            <li data-testid="required-jobs">
              {t("insights.candidate.requiredJobs", {
                count: gap.required_jobs,
              })}
            </li>
            <li data-testid="nice-to-have-jobs">
              {t("insights.candidate.niceToHaveJobs", {
                count: gap.nice_to_have_jobs,
              })}
            </li>
          </ul>
          <p data-testid="band-lift" className="text-sm tabular-nums">
            {gap.band_lift === null
              ? t("insights.candidate.bandLiftUnavailable")
              : t("insights.candidate.bandLift", { count: gap.band_lift })}
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          aria-expanded={open}
          aria-controls={jobsId}
          onClick={() => setOpen((value) => !value)}
        >
          <ChevronDown
            aria-hidden="true"
            data-icon="inline-start"
            className={
              open
                ? "rotate-180 motion-safe:transition-transform"
                : "motion-safe:transition-transform"
            }
          />
          {open
            ? t("insights.candidate.hideJobs", { skill: gap.label })
            : t("insights.candidate.showJobs", { skill: gap.label })}
        </Button>
      </div>
      {open && (
        <ul id={jobsId} className="flex flex-col border-t">
          {gap.jobs.map((lift) => (
            <JobLiftItem
              key={`${lift.job.job_id}-${lift.severity}`}
              lift={lift}
            />
          ))}
        </ul>
      )}
      <CourseLinkList links={gap.course_links} />
    </li>
  );
}
