import { useState } from "react";
import { useTranslation } from "react-i18next";

import { CommunitySkillTable } from "@/components/insights/CommunitySkillTable";
import { CourseLinkAdminList } from "@/components/insights/CourseLinkAdminList";
import { CourseLinkForm } from "@/components/insights/CourseLinkForm";
import { InsightsFreshness } from "@/components/insights/InsightsFreshness";
import { SkillJobList } from "@/components/insights/SkillJobList";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { useToast } from "@/components/patterns/toastContext";
import { courseLinkErrorMessage } from "@/lib/insights/errors";
import type { CourseLink } from "@/lib/insights/insightsApi";
import { MAX_LINKS_PER_SKILL } from "@/lib/insights/schemas";
import {
  useCommunityInsights,
  useCourseLinks,
  useCreateCourseLink,
  useRemoveCourseLink,
  useUpdateCourseLink,
} from "@/lib/insights/useInsights";

/**
 * Community_Insights and Course_Links for HL_Admin (skill-gap-insights 4, 5).
 *
 * Counts only: no Candidate is named or listed (4.3), and a Candidate count
 * under the threshold arrives from the server with no value (4.4).
 */
export function AdminSkillInsightsPage() {
  const { t } = useTranslation();
  const toast = useToast();
  const community = useCommunityInsights();
  const links = useCourseLinks();
  const create = useCreateCourseLink();
  const update = useUpdateCourseLink();
  const remove = useRemoveCourseLink();
  const [selectedSkill, setSelectedSkill] = useState<string | null>(null);

  const skills = community.data?.skills ?? [];
  const labels = new Map(skills.map((skill) => [skill.skill, skill.label]));
  const selected = skills.find((skill) => skill.skill === selectedSkill);

  const removeLink = (link: CourseLink) => {
    remove.mutate(link.id, {
      onSuccess: () => toast({ message: t("insights.courseLinks.removed") }),
      onError: (error) => {
        const message = courseLinkErrorMessage(error);
        toast({ tone: "error", message: t(message.key, message.values) });
      },
    });
  };

  return (
    <Page width="wide">
      <PageHeader
        title={t("insights.admin.title")}
        description={t("insights.admin.intro")}
      />
      <Panel title={t("insights.admin.tableTitle")} testId="community-skills">
        {community.isPending ? (
          <LoadingState />
        ) : community.isError ? (
          <ErrorState
            message={t("matching.errors.generic")}
            onRetry={() => void community.refetch()}
          />
        ) : (
          <>
            <InsightsFreshness
              scope="admin"
              basedOn={t("insights.admin.basedOn", {
                jobs: community.data.open_jobs,
                candidates: community.data.eligible_candidates,
              })}
              computedAt={community.data.computed_at}
              updating={community.data.updating}
            />
            {skills.length === 0 ? (
              <EmptyState
                testId="community-skills-empty"
                title={t("insights.admin.empty")}
              />
            ) : (
              <CommunitySkillTable
                skills={skills}
                threshold={community.data.small_group_threshold}
                selectedSkill={selectedSkill}
                onSelectSkill={setSelectedSkill}
              />
            )}
          </>
        )}
      </Panel>
      {selected && (
        <SkillJobList
          skill={selected.skill}
          label={selected.label}
          onClose={() => setSelectedSkill(null)}
        />
      )}
      <Panel
        title={t("insights.courseLinks.title")}
        description={t("insights.courseLinks.intro", {
          limit: MAX_LINKS_PER_SKILL,
        })}
        testId="course-links-admin"
      >
        <section
          className="flex flex-col gap-3"
          aria-labelledby="course-link-add"
        >
          <h3 id="course-link-add" className="text-base font-semibold">
            {t("insights.courseLinks.addTitle")}
          </h3>
          <CourseLinkForm
            id="course-link-new"
            mode="create"
            skillOptions={skills}
            onSubmit={async (values) => {
              await create.mutateAsync(values);
              toast({ message: t("insights.courseLinks.added") });
            }}
          />
        </section>
        {links.isPending ? (
          <LoadingState />
        ) : links.isError ? (
          <ErrorState
            message={t("matching.errors.generic")}
            onRetry={() => void links.refetch()}
          />
        ) : (
          <CourseLinkAdminList
            links={links.data}
            labels={labels}
            onUpdate={async (id, values) => {
              await update.mutateAsync({ id, update: values });
              toast({ message: t("insights.courseLinks.saved") });
            }}
            onRemove={removeLink}
          />
        )}
      </Panel>
    </Page>
  );
}

export default AdminSkillInsightsPage;
