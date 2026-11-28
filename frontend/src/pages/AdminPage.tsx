import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { PartState } from "@/components/dashboard/PartState";
import { BrandBand } from "@/components/layout/BrandBand";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { FIELD_CONTROL_CLASS } from "@/components/patterns/FilterToolbar";
import { EmptyState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { adminApplicationPath } from "@/lib/applications/paths";
import { useSession } from "@/lib/auth/useSession";
import { adminCandidatePath } from "@/lib/candidates/paths";
import { formatDay, formatTime } from "@/lib/dashboard/businessDay";
import type { AttentionRule } from "@/lib/dashboard/types";
import {
  useApplicationAttention,
  useInactiveCandidates,
  useJobAttention,
  useOwnerEmails,
  useRegisteredQueue,
  useToday,
} from "@/lib/dashboard/useDashboard";
import { adminJobPath } from "@/lib/jobs/paths";
import { useApprovalQueue } from "@/lib/referrers/useApprovalQueue";
import { usePendingOutcome } from "@/lib/scheduling/useScheduling";
import { adminReferrerAccountPath } from "@/lib/threads/paths";

const RULES: readonly AttentionRule[] = [
  "application_stalled",
  "candidate_inactive",
  "job_no_interest",
  "job_expiring",
];
const linkClass = "font-medium underline-offset-4 hover:underline";

interface AttentionRow {
  key: string;
  rule: AttentionRule;
  title: string;
  detail: string;
  to: string;
}

function QueueList({
  items,
}: {
  items: { key: string; to: string; title: string; detail: string }[];
}) {
  return (
    <ul className="flex flex-col divide-y">
      {items.map((item) => (
        <li key={item.key} className="flex flex-col gap-0.5 py-2">
          <Link to={item.to} className={linkClass}>
            <span dir="auto">{item.title}</span>
          </Link>
          <span className="text-muted-foreground text-xs">{item.detail}</span>
        </li>
      ))}
    </ul>
  );
}

/**
 * HL_Admin Home_Dashboard (admin-dashboard-and-analytics 1, 2, 3): three
 * queues, Needs_Attention and Today. Each part loads and fails on its own; the
 * page has links only, never an action (1.6, 2.9).
 */
export function AdminPage() {
  const { t, i18n } = useTranslation();
  const lang = i18n.language;
  const { session } = useSession();
  const registered = useRegisteredQueue();
  const referrers = useApprovalQueue();
  const writeUps = usePendingOutcome();
  const applications = useApplicationAttention();
  const inactive = useInactiveCandidates();
  const noInterest = useJobAttention("job_no_interest");
  const expiring = useJobAttention("job_expiring");
  const today = useToday();
  const owners = useOwnerEmails(
    today.data?.map((meeting) => meeting.owner_admin_account_id) ?? [],
  );
  const [rule, setRule] = useState<AttentionRule | "">("");

  const days = (n: number) => t("dashboard.days", { count: n });
  const parts = [
    {
      rule: "application_stalled" as const,
      query: applications,
      rows: (): AttentionRow[] =>
        (applications.data ?? []).map((item) => ({
          key: `a-${item.application_id}`,
          rule: "application_stalled",
          title:
            [item.candidate_name, item.job_title].filter(Boolean).join(" · ") ||
            t("dashboard.attention.unnamedApplication"),
          detail: t("dashboard.attention.stalled", {
            status: t(`applications.status.${item.status}`),
            days: days(item.days),
          }),
          to: adminApplicationPath(item.application_id),
        })),
    },
    {
      rule: "candidate_inactive" as const,
      query: inactive,
      rows: (): AttentionRow[] =>
        (inactive.data ?? []).map((item) => ({
          key: `c-${item.record_id}`,
          rule: "candidate_inactive",
          title: item.full_name,
          detail: t("dashboard.attention.inactive", { days: days(item.days) }),
          to: adminCandidatePath(item.record_id),
        })),
    },
    {
      rule: "job_no_interest" as const,
      query: noInterest,
      rows: (): AttentionRow[] =>
        (noInterest.data ?? []).map((item) => ({
          key: `n-${item.job_id}`,
          rule: "job_no_interest",
          title: `${item.title} · ${item.company_name}`,
          detail: t("dashboard.attention.noInterest", {
            days: days(item.days),
          }),
          to: adminJobPath(item.job_id),
        })),
    },
    {
      rule: "job_expiring" as const,
      query: expiring,
      rows: (): AttentionRow[] =>
        (expiring.data ?? []).map((item) => ({
          key: `e-${item.job_id}`,
          rule: "job_expiring",
          title: `${item.title} · ${item.company_name}`,
          detail: t("dashboard.attention.expiring", { days: days(item.days) }),
          to: adminJobPath(item.job_id),
        })),
    },
  ];
  const shown = parts.filter((part) => rule === "" || part.rule === rule);
  const attentionPending = shown.some((part) => part.query.isPending);
  const attentionRows = shown.flatMap((part) =>
    part.query.isSuccess ? part.rows() : [],
  );
  const failed = shown.filter((part) => part.query.isError);

  return (
    <>
      <BrandBand />
      <Page width="wide">
        <PageHeader
          title={t("admin.title")}
          description={t("dashboard.home.intro")}
        />
        <div className="grid gap-4 lg:grid-cols-3">
          <Panel
            title={t("dashboard.queues.registered", {
              count: registered.data?.length ?? 0,
            })}
            testId="queue-registered"
          >
            <PartState
              query={registered}
              testId="queue-registered"
              isEmpty={(data) => data.length === 0}
              empty={t("dashboard.queues.none")}
            >
              {(data) => (
                <QueueList
                  items={data.map((item) => ({
                    key: item.record_id,
                    to: adminCandidatePath(item.record_id),
                    title: item.full_name,
                    detail: t("dashboard.queues.waitingSince", {
                      date: formatDay(item.waiting_since, lang),
                    }),
                  }))}
                />
              )}
            </PartState>
          </Panel>
          <Panel
            title={t("dashboard.queues.referrers", {
              count: referrers.data?.length ?? 0,
            })}
            testId="queue-referrers"
          >
            <PartState
              query={referrers}
              testId="queue-referrers"
              isEmpty={(data) => data.length === 0}
              empty={t("dashboard.queues.none")}
            >
              {(data) => (
                <QueueList
                  items={data.map((item) => ({
                    key: item.account_id,
                    to: adminReferrerAccountPath(item.account_id),
                    title: `${item.full_name} · ${item.company_name}`,
                    detail: t("dashboard.queues.waitingSince", {
                      date: formatDay(item.created_at, lang),
                    }),
                  }))}
                />
              )}
            </PartState>
          </Panel>
          <Panel
            title={t("dashboard.queues.writeUps", {
              count: writeUps.data?.length ?? 0,
            })}
            testId="queue-write-ups"
          >
            <PartState
              query={writeUps}
              testId="queue-write-ups"
              isEmpty={(data) => data.length === 0}
              empty={t("dashboard.queues.none")}
            >
              {(data) => (
                <QueueList
                  items={data.map((meeting) => ({
                    key: meeting.id,
                    to: adminCandidatePath(meeting.record_id),
                    title: t("dashboard.queues.meetingOn", {
                      date: formatDay(meeting.start, lang),
                    }),
                    detail: t(`scheduling.format.kinds.${meeting.format.kind}`),
                  }))}
                />
              )}
            </PartState>
          </Panel>
        </div>
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
          <Panel
            title={t("dashboard.attention.title")}
            testId="needs-attention"
            actions={
              <label className="flex items-center gap-2 text-sm">
                <span>{t("dashboard.attention.filter")}</span>
                <select
                  className={`${FIELD_CONTROL_CLASS} w-auto`}
                  value={rule}
                  onChange={(event) =>
                    setRule(event.target.value as AttentionRule | "")
                  }
                >
                  <option value="">{t("dashboard.attention.allRules")}</option>
                  {RULES.map((value) => (
                    <option key={value} value={value}>
                      {t(`dashboard.rules.${value}`)}
                    </option>
                  ))}
                </select>
              </label>
            }
          >
            {failed.map((part) => (
              <p
                key={part.rule}
                role="status"
                data-testid={`attention-unavailable-${part.rule}`}
                className="text-muted-foreground text-sm"
              >
                {t(`dashboard.attention.unavailable.${part.rule}`)}
              </p>
            ))}
            {attentionPending ? (
              <LoadingState />
            ) : attentionRows.length === 0 ? (
              failed.length === 0 && (
                <EmptyState
                  testId="needs-attention-empty"
                  title={t("dashboard.attention.none")}
                />
              )
            ) : (
              <ul
                className="flex flex-col divide-y"
                data-testid="attention-list"
              >
                {attentionRows.map((row) => (
                  <li
                    key={row.key}
                    data-rule={row.rule}
                    className="flex flex-col gap-0.5 py-2"
                  >
                    <span className="text-muted-foreground text-xs">
                      {t(`dashboard.rules.${row.rule}`)}
                    </span>
                    <Link to={row.to} className={linkClass}>
                      <span dir="auto">{row.title}</span>
                    </Link>
                    <span className="text-sm">{row.detail}</span>
                  </li>
                ))}
              </ul>
            )}
          </Panel>
          <Panel title={t("dashboard.today.title")} testId="today">
            <PartState
              query={today}
              testId="today"
              isEmpty={(data) => data.length === 0}
              empty={t("dashboard.today.none")}
            >
              {(data) => (
                <ul className="flex flex-col divide-y">
                  {data.map((meeting) => (
                    <li
                      key={meeting.meeting_id}
                      className="flex flex-col gap-0.5 py-2"
                    >
                      <span className="font-semibold tabular-nums">
                        {formatTime(meeting.start, lang)}
                      </span>
                      <Link
                        to={adminCandidatePath(meeting.record_id)}
                        className={linkClass}
                      >
                        <span dir="auto">{meeting.candidate_name}</span>
                      </Link>
                      <span className="text-muted-foreground text-xs">
                        {t("dashboard.today.detail", {
                          minutes: meeting.duration_minutes,
                          format: t(
                            `scheduling.format.kinds.${meeting.format}`,
                          ),
                          owner:
                            meeting.owner_admin_account_id === session?.id
                              ? t("dashboard.today.you")
                              : (owners.get(meeting.owner_admin_account_id) ??
                                t("dashboard.today.anotherAdmin")),
                        })}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </PartState>
          </Panel>
        </div>
      </Page>
    </>
  );
}

export default AdminPage;
