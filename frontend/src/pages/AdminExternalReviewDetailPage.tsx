import { CircleAlert, ExternalLink } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link, useNavigate, useParams } from "react-router";

import { BidiText } from "@/components/BidiText";
import { DuplicateFlagBadge } from "@/components/externalJobs/DuplicateFlagBadge";
import { MaterialChangeDiff } from "@/components/externalJobs/MaterialChangeDiff";
import { ReviewApprovalForm } from "@/components/externalJobs/ReviewApprovalForm";
import { ReviewRejectDialog } from "@/components/externalJobs/ReviewRejectDialog";
import { formatDate, formatDateTime } from "@/components/jobs/format";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import { FormError } from "@/components/patterns/FormField";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { conflictStatus, externalJobErrorKey } from "@/lib/externalJobs/errors";
import type {
  NormalizedField,
  NormalizedJobFields,
  ReviewItemDetail,
} from "@/lib/externalJobs/externalJobsApi";
import { ADMIN_EXTERNAL_REVIEW_PATH } from "@/lib/externalJobs/paths";
import {
  useApproveReviewItem,
  useRejectReviewItem,
  useReviewItem,
} from "@/lib/externalJobs/useExternalJobs";
import { adminJobPath } from "@/lib/jobs/paths";
import type { DecisionState } from "@/pages/AdminExternalReviewQueuePage";

const SINGLE_FIELDS = [
  "title",
  "company",
  "location",
  "workplace_type",
  "employment_type",
  "seniority",
  "closing_date",
  "description",
] as const;
const LIST_FIELDS = [
  "skills",
  "requirements",
  "preferred_qualifications",
] as const;

function Evidence({
  field,
  source,
}: {
  field: NormalizedField;
  source: string | null;
}) {
  const { t } = useTranslation();
  if (!field.evidence || !source) {
    return (
      <span className="text-muted-foreground text-xs">
        {t("externalJobs.detail.noEvidence")}
      </span>
    );
  }
  return (
    <blockquote
      dir="auto"
      className="border-border text-muted-foreground border-s-2 ps-2 text-xs break-words whitespace-pre-wrap"
    >
      {source.slice(field.evidence.start, field.evidence.end)}
    </blockquote>
  );
}

const DROPPED = /^([a-z_]+)_dropped:([a-z_]+)$/;

function FieldWarnings({ warnings }: { warnings: readonly string[] }) {
  const { t } = useTranslation();
  if (warnings.length === 0) return null;
  // "<list>_dropped:<reason>" holds a colon, i18next's namespace separator, so
  // it is split here rather than used as a key.
  const label = (warning: string) => {
    const dropped = DROPPED.exec(warning);
    if (dropped) {
      return t(`externalJobs.warning.dropped.${dropped[2]}`, {
        field: t(`externalJobs.fields.${dropped[1]}`, {
          defaultValue: dropped[1],
        }),
        defaultValue: warning,
      });
    }
    return t(`externalJobs.warning.${warning}`, { defaultValue: warning });
  };
  return (
    <ul className="flex flex-col gap-1">
      {warnings.map((warning) => (
        <li
          key={warning}
          data-testid="normalization-warning"
          className="text-destructive inline-flex items-center gap-1 text-xs"
        >
          <CircleAlert aria-hidden="true" className="size-3.5" />
          {label(warning)}
        </li>
      ))}
    </ul>
  );
}

function Confidence({ value }: { value: number }) {
  const { t, i18n } = useTranslation();
  return (
    <span className="text-muted-foreground text-xs tabular-nums">
      {t("externalJobs.detail.confidence", {
        value: new Intl.NumberFormat(i18n.language, {
          style: "percent",
          maximumFractionDigits: 0,
        }).format(value),
      })}
    </span>
  );
}

/** The Normalized_Job, each field with its evidence, confidence and warnings (15.3, 24.2). */
function NormalizedJobPanel({
  job,
  source,
}: {
  job: NormalizedJobFields;
  source: string | null;
}) {
  const { t } = useTranslation();
  return (
    <Panel
      title={t("externalJobs.detail.normalizedTitle")}
      testId="normalized-job"
    >
      <FieldWarnings warnings={job.warnings} />
      <dl className="flex flex-col">
        {SINGLE_FIELDS.map((name) => {
          const field = job[name];
          return (
            <div
              key={name}
              className="grid gap-1 border-b py-3 last:border-0 md:grid-cols-[10rem_minmax(0,1fr)]"
            >
              <dt className="text-sm font-medium">
                {t(`externalJobs.fields.${name}`)}
              </dt>
              <dd className="flex flex-col gap-1 text-sm">
                {field.value === null ? (
                  <span className="text-muted-foreground">
                    {t("externalJobs.detail.noValue")}
                  </span>
                ) : (
                  <span
                    dir="auto"
                    className="break-words whitespace-pre-wrap"
                    data-testid={`normalized-${name}`}
                  >
                    {field.value}
                  </span>
                )}
                <Confidence value={field.confidence} />
                <Evidence field={field} source={source} />
                <FieldWarnings warnings={field.warnings} />
              </dd>
            </div>
          );
        })}
        {LIST_FIELDS.map((name) => (
          <div
            key={name}
            className="grid gap-1 border-b py-3 last:border-0 md:grid-cols-[10rem_minmax(0,1fr)]"
          >
            <dt className="text-sm font-medium">
              {t(`externalJobs.fields.${name}`)}
            </dt>
            <dd className="text-sm">
              {job[name].length === 0 ? (
                <span className="text-muted-foreground">
                  {t("externalJobs.detail.noValue")}
                </span>
              ) : (
                <ul className="flex flex-col gap-2">
                  {job[name].map((field, index) => (
                    <li
                      key={`${name}-${index}`}
                      className="flex flex-col gap-1"
                    >
                      <span dir="auto">{field.value}</span>
                      <Confidence value={field.confidence} />
                      <Evidence field={field} source={source} />
                      <FieldWarnings warnings={field.warnings} />
                    </li>
                  ))}
                </ul>
              )}
            </dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

function SourceContentPanel({ item }: { item: ReviewItemDetail }) {
  const { t } = useTranslation();
  const { provenance } = item;
  return (
    <Panel title={t("externalJobs.detail.sourceTitle")} testId="source-content">
      {provenance.source_content_truncated && (
        <p className="text-muted-foreground text-sm">
          {t("externalJobs.detail.truncated")}
        </p>
      )}
      {item.source_content === null || provenance.source_content_deleted ? (
        <p className="text-muted-foreground text-sm">
          {t("externalJobs.detail.contentDeleted")}
        </p>
      ) : (
        // Text only, never HTML (21.6); its own direction (25.3).
        <p
          dir="auto"
          className="max-h-[32rem] overflow-y-auto text-sm break-words whitespace-pre-wrap"
        >
          {item.source_content}
        </p>
      )}
    </Panel>
  );
}

function ProvenanceCard({ item }: { item: ReviewItemDetail }) {
  const { t, i18n } = useTranslation();
  const p = item.provenance;
  const rows: [string, React.ReactNode][] = [
    ["provider", t(`externalJobs.provider.${p.provider}`)],
    ["company", <BidiText key="c">{p.external_company}</BidiText>],
    [
      "providerJobKey",
      <span key="k" dir="ltr" className="break-all">
        {p.provider_job_key}
      </span>,
    ],
    ["firstSeen", formatDateTime(p.first_seen_at, i18n.language)],
    ["lastSeen", formatDateTime(p.last_seen_at, i18n.language)],
    [
      "posted",
      p.posted_at
        ? formatDate(p.posted_at, i18n.language)
        : t("externalJobs.detail.noValue"),
    ],
    ["presence", t(`externalJobs.presence.${item.presence}`)],
  ];
  return (
    <Panel title={t("externalJobs.detail.provenanceTitle")} testId="provenance">
      <a
        href={p.canonical_source_url}
        target="_blank"
        rel="noopener noreferrer"
        referrerPolicy="no-referrer"
        data-testid="canonical-source-url"
        className="text-primary inline-flex min-h-11 items-center gap-1 text-sm font-medium underline-offset-4 hover:underline"
      >
        {t("externalJobs.detail.openSource")}
        <ExternalLink aria-hidden="true" className="size-4 rtl:-scale-x-100" />
        <span className="sr-only">{t("externalJobs.detail.newTab")}</span>
      </a>
      <p
        dir="ltr"
        className="text-muted-foreground text-start text-xs break-all"
      >
        {p.canonical_source_url}
      </p>
      <dl className="flex flex-col gap-2 text-sm">
        {rows.map(([key, value]) => (
          <div key={key} className="flex flex-col">
            <dt className="text-muted-foreground">
              {t(`externalJobs.provenance.${key}`)}
            </dt>
            <dd>{value}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

function DuplicateFlags({ item }: { item: ReviewItemDetail }) {
  const { t } = useTranslation();
  if (item.duplicate_flags.length === 0) return null;
  return (
    <Panel
      title={t("externalJobs.detail.duplicatesTitle")}
      testId="duplicate-flags"
    >
      <ul className="flex flex-col gap-3">
        {item.duplicate_flags.map((flag) => (
          <li
            key={flag.id}
            className="flex flex-col gap-1 rounded-lg border p-3 text-sm"
          >
            <div className="flex flex-wrap items-center gap-2">
              <DuplicateFlagBadge strength={flag.strength} />
              {flag.other_kind === "job" ? (
                <Link
                  to={adminJobPath(flag.other_id)}
                  className="text-primary font-medium underline-offset-4 hover:underline"
                >
                  <BidiText>{flag.other_title ?? flag.other_id}</BidiText>
                </Link>
              ) : (
                <BidiText className="font-medium">
                  {flag.other_title ?? flag.other_id}
                </BidiText>
              )}
            </div>
            <span className="text-muted-foreground">
              {t(`externalJobs.duplicate.other.${flag.other_kind}`)}
              {flag.other_company && (
                <>
                  {" · "}
                  <BidiText>{flag.other_company}</BidiText>
                </>
              )}
              {flag.other_status && (
                <>
                  {" · "}
                  {flag.other_status}
                </>
              )}
            </span>
            {flag.signals.length > 0 && (
              <span>
                {t("externalJobs.detail.signals", {
                  signals: flag.signals
                    .map((s) =>
                      t(`externalJobs.signal.${s}`, { defaultValue: s }),
                    )
                    .join(", "),
                })}
              </span>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

function History({ item }: { item: ReviewItemDetail }) {
  const { t, i18n } = useTranslation();
  return (
    <Panel
      title={t("externalJobs.detail.historyTitle")}
      testId="review-history"
    >
      {item.history.length === 0 ? (
        <p className="text-muted-foreground text-sm">
          {t("externalJobs.detail.noHistory")}
        </p>
      ) : (
        <ol className="flex flex-col gap-2 text-sm">
          {item.history.map((entry) => (
            <li
              key={entry.id}
              className="flex flex-col gap-0.5 border-b pb-2 last:border-0"
            >
              <span>
                {t(`externalJobs.reviewStatus.${entry.to_status}`)}
                {" · "}
                {entry.actor_is_system
                  ? t("externalJobs.detail.system")
                  : t("externalJobs.detail.admin")}
                {" · "}
                {formatDateTime(entry.created_at, i18n.language)}
              </span>
              {entry.reason_code && (
                <span className="text-muted-foreground">
                  {t(`externalJobs.reason.${entry.reason_code}`)}
                </span>
              )}
              {entry.note && (
                <BidiText className="text-muted-foreground">
                  {entry.note}
                </BidiText>
              )}
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}

/** The decision card: approve and reject, the result announced; a conflict reloads the item (24.4-24.8). */
function DecisionCard({ item }: { item: ReviewItemDetail }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const approve = useApproveReviewItem();
  const reject = useRejectReviewItem();
  const review = useReviewItem(item.id);
  const [problem, setProblem] = useState<string | null>(null);
  const title = item.normalized_job?.title.value ?? "";

  const decided = (decision: DecisionState["decision"]) =>
    void navigate(ADMIN_EXTERNAL_REVIEW_PATH, {
      state: { decision, title } satisfies DecisionState,
    });

  const failed = (error: unknown) => {
    const status = conflictStatus(error);
    setProblem(
      status && /^(Pending_Review|Approved|Rejected)$/.test(status)
        ? t("externalJobs.decision.conflict", {
            status: t(`externalJobs.reviewStatus.${status}`),
          })
        : t(externalJobErrorKey(error)),
    );
    if (status) void review.refetch();
    return false;
  };

  if (item.review_status !== "Pending_Review") {
    return (
      <Panel title={t("externalJobs.decision.title")} testId="decision">
        <p role="status" className="text-sm">
          {t("externalJobs.decision.alreadyDecided", {
            status: t(`externalJobs.reviewStatus.${item.review_status}`),
          })}
        </p>
        {item.linked_job_id && (
          <Link
            to={adminJobPath(item.linked_job_id)}
            className="text-primary text-sm font-medium underline-offset-4 hover:underline"
          >
            {t("externalJobs.decision.openJob")}
          </Link>
        )}
      </Panel>
    );
  }

  return (
    <Panel
      title={t("externalJobs.decision.title")}
      className="border-primary/30"
      testId="decision"
    >
      <div aria-live="assertive">
        <FormError testId="decision-error" message={problem} />
      </div>
      <ReviewApprovalForm
        item={item}
        pending={approve.isPending}
        onApprove={async (body) => {
          setProblem(null);
          try {
            await approve.mutateAsync({ id: item.id, body });
            decided("approved");
            return true;
          } catch (error) {
            return failed(error);
          }
        }}
      />
      <ReviewRejectDialog
        pending={reject.isPending}
        onReject={async (body) => {
          setProblem(null);
          try {
            await reject.mutateAsync({ id: item.id, body });
            decided("rejected");
            return true;
          } catch (error) {
            failed(error);
            return true; // close the dialog; the problem shows on the card
          }
        }}
      />
    </Panel>
  );
}

/** One Review_Item: Normalized_Job beside its source, Provenance, flags, differences, decision (15.3, 24.2-24.8). */
export function AdminExternalReviewDetailPage() {
  const { t } = useTranslation();
  const crumbs = useRouteBreadcrumbs();
  const { reviewItemId } = useParams();
  const item = useReviewItem(reviewItemId);

  if (item.isPending) {
    return (
      <Page width="wide">
        <LoadingState />
      </Page>
    );
  }
  if (item.isError) {
    return (
      <Page width="wide">
        <ErrorState
          message={t(externalJobErrorKey(item.error))}
          onRetry={() => void item.refetch()}
        />
      </Page>
    );
  }
  const data = item.data;
  const title =
    data.normalized_job?.title.value ?? data.provenance.provider_job_key;
  const isChange =
    data.review_kind === "change" || data.review_kind === "change_of_rejected";
  return (
    <Page width="wide">
      <PageHeader
        breadcrumbs={crumbs}
        title={<BidiText>{title}</BidiText>}
        documentTitle={title}
        meta={
          <>
            <span>
              {data.review_kind
                ? t(`externalJobs.kind.${data.review_kind}`)
                : t("externalJobs.kind.new")}
            </span>
            <span>{t(`externalJobs.reviewStatus.${data.review_status}`)}</span>
            <BidiText>{data.provenance.external_company}</BidiText>
          </>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_22rem]">
        <div className="flex min-w-0 flex-col gap-6">
          {data.previous_rejection && (
            <Panel title={t("externalJobs.detail.previousRejection")}>
              <p className="text-sm">
                {data.previous_rejection.reason_code &&
                  t(
                    `externalJobs.reason.${data.previous_rejection.reason_code}`,
                  )}
              </p>
              {data.previous_rejection.note && (
                <BidiText block className="text-sm">
                  {data.previous_rejection.note}
                </BidiText>
              )}
            </Panel>
          )}
          {isChange && (
            <>
              <MaterialChangeDiff
                title={t("externalJobs.detail.diffLastDecision")}
                diffs={data.differences_from_last_decision}
                testId="diff-last-decision"
              />
              {data.linked_job_id && (
                <MaterialChangeDiff
                  title={t("externalJobs.detail.diffLinkedJob")}
                  diffs={data.differences_from_linked_job}
                  testId="diff-linked-job"
                />
              )}
            </>
          )}
          <DuplicateFlags item={data} />
          <div className="grid gap-6 xl:grid-cols-2">
            {data.normalized_job ? (
              <NormalizedJobPanel
                job={data.normalized_job}
                source={data.source_content}
              />
            ) : (
              <Panel title={t("externalJobs.detail.normalizedTitle")}>
                <p className="text-muted-foreground text-sm">
                  {t(`externalJobs.normalization.${data.normalization_status}`)}
                </p>
              </Panel>
            )}
            <SourceContentPanel item={data} />
          </div>
          <History item={data} />
        </div>
        <aside
          className="flex flex-col gap-6"
          aria-label={t("externalJobs.detail.aside")}
        >
          <DecisionCard key={data.id} item={data} />
          <ProvenanceCard item={data} />
        </aside>
      </div>
    </Page>
  );
}

export default AdminExternalReviewDetailPage;
