import { useState } from "react";
import { useTranslation } from "react-i18next";

import { BidiText } from "@/components/BidiText";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { type Column, DataTable } from "@/components/patterns/DataTable";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { StatusBadge } from "@/components/patterns/StatusBadge";
import { TableLink } from "@/components/patterns/TableLink";
import { Button } from "@/components/ui/button";
import { adminCandidatePath, SCHEDULING_ANCHOR } from "@/lib/candidates/paths";
import { useCandidateRecordAdmin } from "@/lib/candidates/useAdminReview";
import {
  mergeMeetingSections,
  windowDays,
} from "@/lib/scheduling/mergeSections";
import type { MeetingAdmin } from "@/lib/scheduling/schedulingApi";
import { formatInstant } from "@/lib/scheduling/time";
import {
  useMeetingsOnDays,
  usePendingOutcome,
} from "@/lib/scheduling/useScheduling";

const WINDOW_STEP = 7;
const NAME_STALE_MS = 5 * 60_000;

/** Scheduling panel of the meeting's record (requirements 7.2, 7.4). */
function meetingLink(meeting: MeetingAdmin): string {
  return `${adminCandidatePath(meeting.record_id)}#${SCHEDULING_ANCHOR}`;
}

/**
 * Candidate name for a meeting through the existing admin record read (gap
 * G2); the row stays usable with a generic label if the lookup fails.
 */
function CandidateCell({ meeting }: { meeting: MeetingAdmin }) {
  const { t } = useTranslation();
  const record = useCandidateRecordAdmin(meeting.record_id, {
    staleTime: NAME_STALE_MS,
  });
  return (
    <TableLink to={meetingLink(meeting)}>
      {record.data ? (
        <BidiText>{record.data.full_name}</BidiText>
      ) : record.isPending ? (
        <span className="text-muted-foreground">
          {t("schedulingOverview.nameLoading")}
        </span>
      ) : (
        t("schedulingOverview.candidateRecord")
      )}
    </TableLink>
  );
}

/**
 * HL_Admin overview of one-on-one meetings (requirement 7), built only on
 * the existing meeting-listing contract: pending-outcome plus a window of
 * per-day reads starting today (design 3.9).
 */
export function AdminSchedulingPage() {
  const { t, i18n } = useTranslation();
  const [dayCount, setDayCount] = useState(WINDOW_STEP);
  const [today] = useState(() => new Date());
  const days = windowDays(today, dayCount);
  const pending = usePendingOutcome();
  const dayQueries = useMeetingsOnDays(days);

  const columns: Column<MeetingAdmin>[] = [
    {
      id: "candidate",
      header: t("schedulingOverview.columns.candidate"),
      cell: (meeting) => <CandidateCell meeting={meeting} />,
    },
    {
      id: "when",
      header: t("schedulingOverview.columns.when"),
      cell: (meeting) => (
        <time dateTime={meeting.start}>
          {formatInstant(meeting.start, i18n.language)}
        </time>
      ),
    },
    {
      id: "status",
      header: t("schedulingOverview.columns.status"),
      cell: (meeting) => (
        <StatusBadge
          kind="meeting"
          value={meeting.status}
          testId="meeting-status"
        />
      ),
    },
    {
      id: "format",
      header: t("schedulingOverview.columns.format"),
      cell: (meeting) => t(`scheduling.format.kinds.${meeting.format.kind}`),
    },
  ];

  const failed = [pending, ...dayQueries].filter((query) => query.isError);
  const loading =
    pending.isPending || dayQueries.some((query) => query.isPending);

  let body;
  if (failed.length > 0) {
    body = (
      <ErrorState
        message={t("schedulingOverview.loadError")}
        onRetry={() => {
          for (const query of failed) void query.refetch();
        }}
      />
    );
  } else if (loading) {
    body = <LoadingState />;
  } else {
    const sections = mergeMeetingSections(
      pending.data ?? [],
      dayQueries.flatMap((query) => query.data ?? []),
    );
    const lastDay = new Intl.DateTimeFormat(i18n.language, {
      dateStyle: "medium",
    }).format(new Date(`${days.at(-1)}T12:00:00`));
    body =
      sections.awaiting.length === 0 && sections.other.length === 0 ? (
        <>
          <EmptyState
            testId="scheduling-empty"
            title={t("schedulingOverview.empty")}
            description={t("schedulingOverview.emptyBody")}
          />
          <MoreDays onClick={() => setDayCount((n) => n + WINDOW_STEP)} />
        </>
      ) : (
        <>
          <Panel
            title={t("schedulingOverview.awaiting")}
            description={t("schedulingOverview.awaitingHelp")}
            testId="section-awaiting"
          >
            {sections.awaiting.length === 0 ? (
              <p className="text-muted-foreground text-sm">
                {t("schedulingOverview.awaitingEmpty")}
              </p>
            ) : (
              <DataTable
                caption={t("schedulingOverview.awaiting")}
                columns={columns}
                rows={sections.awaiting}
                rowKey={(meeting) => meeting.id}
                rowTestId="meeting-row"
              />
            )}
          </Panel>
          <Panel
            title={t("schedulingOverview.upcoming")}
            description={t("schedulingOverview.upcomingHelp", {
              last: lastDay,
            })}
            testId="section-upcoming"
          >
            {sections.other.length === 0 ? (
              <p className="text-muted-foreground text-sm">
                {t("schedulingOverview.upcomingEmpty")}
              </p>
            ) : (
              <DataTable
                caption={t("schedulingOverview.upcoming")}
                columns={columns}
                rows={sections.other}
                rowKey={(meeting) => meeting.id}
                rowTestId="meeting-row"
              />
            )}
            <MoreDays onClick={() => setDayCount((n) => n + WINDOW_STEP)} />
          </Panel>
        </>
      );
  }

  return (
    <Page>
      <PageHeader
        title={t("schedulingOverview.title")}
        description={t("schedulingOverview.description")}
      />
      {body}
    </Page>
  );
}

function MoreDays({ onClick }: { onClick: () => void }) {
  const { t } = useTranslation();
  return (
    <Button
      type="button"
      variant="outline"
      className="self-start"
      onClick={onClick}
    >
      {t("schedulingOverview.more")}
    </Button>
  );
}

export default AdminSchedulingPage;
