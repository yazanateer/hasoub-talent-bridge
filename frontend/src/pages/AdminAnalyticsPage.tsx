import { useState } from "react";
import { useTranslation } from "react-i18next";

import { BarList } from "@/components/dashboard/BarList";
import type { Bar } from "@/lib/dashboard/analyticsRows";
import { ExportCsvButton } from "@/components/dashboard/ExportCsvButton";
import { PartState } from "@/components/dashboard/PartState";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { DataTable } from "@/components/patterns/DataTable";
import { FIELD_CONTROL_CLASS } from "@/components/patterns/FilterToolbar";
import { Panel } from "@/components/patterns/Panel";
import { defaultPeriod } from "@/lib/dashboard/businessDay";
import {
  applicationBars,
  monthBars,
  stateBars,
} from "@/lib/dashboard/analyticsRows";
import type { ReferralJobRank } from "@/lib/dashboard/types";
import {
  useApplicationStatusCounts,
  useCandidateAnalytics,
  useReferralRanking,
} from "@/lib/dashboard/useDashboard";

function barRows(header: [string, string], bars: readonly Bar[]): string[][] {
  return [header, ...bars.map((bar) => [bar.label, String(bar.value)])];
}

/**
 * Analytics_View (admin-dashboard-and-analytics 6): candidates per state,
 * applications per status with Stale apart, placements per month, the median
 * days to placement and referral jobs by submitted applications. Every figure
 * is printed as text and each panel exports its own rows as CSV.
 */
export function AdminAnalyticsPage() {
  const { t, i18n } = useTranslation();
  const [period, setPeriod] = useState(() => defaultPeriod(new Date()));
  const candidates = useCandidateAnalytics(period.from, period.to);
  const applications = useApplicationStatusCounts();
  const referrals = useReferralRanking();
  const number = new Intl.NumberFormat(i18n.language);
  const countHeader = t("dashboard.analytics.count");

  const referralRows = (data: readonly ReferralJobRank[]) => [
    [
      t("jobs.fields.title"),
      t("jobs.fields.companyName"),
      t("dashboard.jobs.submitted"),
    ],
    ...data.map((rank) => [
      rank.title,
      rank.company_name,
      String(rank.submitted),
    ]),
  ];

  return (
    <Page width="wide">
      <PageHeader
        title={t("dashboard.analytics.title")}
        description={t("dashboard.analytics.intro")}
      />
      <fieldset className="flex flex-wrap items-end gap-3">
        <legend className="mb-2 text-sm font-medium">
          {t("dashboard.analytics.period")}
        </legend>
        <label className="flex flex-col gap-1 text-sm">
          {t("dashboard.analytics.from")}
          <input
            type="date"
            className={`${FIELD_CONTROL_CLASS} w-auto`}
            value={period.from}
            onChange={(event) =>
              setPeriod((current) => ({ ...current, from: event.target.value }))
            }
          />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          {t("dashboard.analytics.to")}
          <input
            type="date"
            className={`${FIELD_CONTROL_CLASS} w-auto`}
            value={period.to}
            onChange={(event) =>
              setPeriod((current) => ({ ...current, to: event.target.value }))
            }
          />
        </label>
      </fieldset>
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Panel
          title={t("dashboard.analytics.byState")}
          testId="analytics-by-state"
          actions={
            candidates.data && (
              <ExportCsvButton
                filename="candidates-by-state.csv"
                rows={() =>
                  barRows(
                    [t("dashboard.pipeline.state"), countHeader],
                    stateBars(t, candidates.data),
                  )
                }
              />
            )
          }
        >
          <PartState
            query={candidates}
            testId="analytics-by-state"
            isEmpty={() => false}
            empty=""
          >
            {(data) => (
              <BarList
                testId="bars-by-state"
                bars={stateBars(t, data)}
                caption={t("dashboard.analytics.byState")}
                labelHeader={t("dashboard.pipeline.state")}
                valueHeader={countHeader}
              />
            )}
          </PartState>
        </Panel>
        <Panel
          title={t("dashboard.analytics.applications")}
          description={t("dashboard.analytics.applicationsNote")}
          testId="analytics-applications"
          actions={
            applications.data && (
              <ExportCsvButton
                filename="applications-by-status.csv"
                rows={() =>
                  barRows(
                    [t("dashboard.analytics.status"), countHeader],
                    applicationBars(t, applications.data),
                  )
                }
              />
            )
          }
        >
          <PartState
            query={applications}
            testId="analytics-applications"
            isEmpty={() => false}
            empty=""
          >
            {(data) => (
              <BarList
                testId="bars-applications"
                bars={applicationBars(t, data)}
                caption={t("dashboard.analytics.applications")}
                labelHeader={t("dashboard.analytics.status")}
                valueHeader={countHeader}
              />
            )}
          </PartState>
        </Panel>
        <Panel
          title={t("dashboard.analytics.placements")}
          testId="analytics-placements"
          actions={
            candidates.data && (
              <ExportCsvButton
                filename="placements-per-month.csv"
                rows={() =>
                  barRows(
                    [
                      t("dashboard.analytics.month"),
                      t("dashboard.analytics.placed"),
                    ],
                    monthBars(candidates.data),
                  )
                }
              />
            )
          }
        >
          <PartState
            query={candidates}
            testId="analytics-placements"
            isEmpty={() => false}
            empty=""
          >
            {(data) => (
              <div className="flex flex-col gap-4">
                <BarList
                  testId="bars-placements"
                  bars={monthBars(data)}
                  caption={t("dashboard.analytics.placements")}
                  labelHeader={t("dashboard.analytics.month")}
                  valueHeader={t("dashboard.analytics.placed")}
                />
                <p data-testid="median" className="text-sm">
                  {data.median_days_to_placed === null
                    ? t("dashboard.analytics.medianNotEnough")
                    : t("dashboard.analytics.median", {
                        days: number.format(data.median_days_to_placed),
                      })}
                </p>
              </div>
            )}
          </PartState>
        </Panel>
        <Panel
          title={t("dashboard.analytics.referralJobs")}
          testId="analytics-referrals"
          actions={
            referrals.data && (
              <ExportCsvButton
                filename="referral-jobs.csv"
                rows={() => referralRows(referrals.data)}
              />
            )
          }
        >
          <PartState
            query={referrals}
            testId="analytics-referrals"
            isEmpty={(data) => data.length === 0}
            empty={t("dashboard.analytics.noReferralJobs")}
          >
            {(data) => (
              <DataTable
                caption={t("dashboard.analytics.referralJobs")}
                rows={data}
                rowKey={(rank) => rank.job_id}
                testId="referral-ranking"
                columns={[
                  {
                    id: "title",
                    header: t("jobs.fields.title"),
                    cell: (rank) => <span dir="auto">{rank.title}</span>,
                  },
                  {
                    id: "company",
                    header: t("jobs.fields.companyName"),
                    cell: (rank) => <span dir="auto">{rank.company_name}</span>,
                  },
                  {
                    id: "submitted",
                    header: t("dashboard.jobs.submitted"),
                    cell: (rank) => number.format(rank.submitted),
                  },
                ]}
              />
            )}
          </PartState>
        </Panel>
      </div>
    </Page>
  );
}

export default AdminAnalyticsPage;
