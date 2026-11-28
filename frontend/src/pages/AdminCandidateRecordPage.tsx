import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { CalendarClock, FolderOpen, MessagesSquare } from "lucide-react";
import { Link, useParams } from "react-router";
import { z } from "zod";

import { BidiText } from "@/components/BidiText";
import { CandidateMatchesPanel } from "@/components/CandidateMatchesPanel";
import { JobAlertAdminCard } from "@/components/jobAlerts/JobAlertAdminCard";
import { useRouteBreadcrumbs } from "@/components/layout/useRouteBreadcrumbs";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Panel } from "@/components/patterns/Panel";
import { StatusBadge } from "@/components/patterns/StatusBadge";
import { AdminSchedulingPanel } from "@/components/scheduling/AdminSchedulingPanel";
import { Button } from "@/components/ui/button";
import { errorBody } from "@/lib/candidates/candidatesApi";
import {
  adminCandidateFilePath,
  adminCandidatePath,
  SCHEDULING_ANCHOR,
  THREADS_ANCHOR,
} from "@/lib/candidates/paths";
import {
  useApprove,
  useCandidateRecordAdmin,
  useDecline,
  useMoveToReview,
} from "@/lib/candidates/useAdminReview";

const declineSchema = z.object({
  message: z
    .string()
    .trim()
    .min(1, "review.errors.message")
    .max(2000, "review.errors.message"),
});

type DeclineForm = z.infer<typeof declineSchema>;

const KNOWN_ERRORS = new Set([
  "transition_not_permitted",
  "not_found",
  "dependency_unavailable",
]);

function actionErrorKey(error: unknown): string {
  const code = errorBody(error)?.code;
  return code && KNOWN_ERRORS.has(code)
    ? `review.errors.${code}`
    : "review.errors.generic";
}

const PROFILE_FIELDS = [
  "contact_email",
  "phone_number",
  "location",
  "years_experience",
  "desired_title",
  "key_skills",
  "preferred_languages",
  "profile_url",
  "summary",
] as const;

export function AdminCandidateRecordPage() {
  const { t } = useTranslation();
  const { recordId = "" } = useParams();
  const record = useCandidateRecordAdmin(recordId);
  const moveToReview = useMoveToReview(recordId);
  const approve = useApprove(recordId);
  const decline = useDecline(recordId);
  const {
    register,
    handleSubmit,
    formState: { errors },
  } = useForm<DeclineForm>({ resolver: zodResolver(declineSchema) });

  const crumbs = useRouteBreadcrumbs();

  if (record.isPending) {
    return (
      <Page>
        <LoadingState />
      </Page>
    );
  }
  if (record.isError) {
    return (
      <Page>
        <ErrorState
          message={t(actionErrorKey(record.error))}
          onRetry={() => void record.refetch()}
        />
      </Page>
    );
  }

  const candidate = record.data;
  const state = candidate.lifecycle_state;
  const busy = moveToReview.isPending || approve.isPending || decline.isPending;
  const actionError = moveToReview.error ?? approve.error ?? decline.error;
  const onDecline = handleSubmit((values) =>
    decline.mutateAsync(values.message).catch(() => undefined),
  );
  const hasScheduling = state !== "Registered";
  const quickLink =
    "text-brand inline-flex items-center gap-2 text-sm font-medium underline-offset-4 hover:underline";

  return (
    <Page width="wide">
      <PageHeader
        breadcrumbs={crumbs}
        title={<BidiText>{candidate.full_name}</BidiText>}
        documentTitle={candidate.full_name}
        meta={
          <>
            <span className="font-medium">{t("candidate.profile.status")}</span>
            <StatusBadge
              kind="lifecycle"
              value={state}
              testId="lifecycle-state"
            />
          </>
        }
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="flex min-w-0 flex-col gap-6">
          <Panel title={t("review.record.profile")}>
            <dl className="wide:grid-cols-[minmax(10rem,auto)_1fr] grid gap-x-6 gap-y-3 text-sm">
              {PROFILE_FIELDS.map((field) => {
                const value = candidate[field];
                const text = Array.isArray(value) ? value.join(", ") : value;
                return text === null ||
                  text === undefined ||
                  text === "" ? null : (
                  <div key={field} className="contents">
                    <dt className="text-muted-foreground">
                      {t(`candidate.fields.${field}`)}
                    </dt>
                    <dd
                      dir="auto"
                      className="text-start break-words whitespace-pre-line"
                    >
                      {text}
                    </dd>
                  </div>
                );
              })}
            </dl>
          </Panel>
          {state === "Declined" && candidate.decline_message && (
            <Panel title={t("review.record.declineMessage")}>
              <BidiText block className="whitespace-pre-line">
                {candidate.decline_message}
              </BidiText>
            </Panel>
          )}
          {(state === "Under_Review" || state === "One_on_One_Scheduled") && (
            <form
              noValidate
              onSubmit={onDecline}
              className="bg-card wide:p-6 flex flex-col gap-3 rounded-lg border p-4"
            >
              <label
                htmlFor="decline-message"
                className="text-lg font-semibold"
              >
                {t("review.record.declineLabel")}
              </label>
              <p
                id="decline-message-help"
                className="text-muted-foreground text-sm"
              >
                {t("review.record.declineHint")}
              </p>
              <textarea
                id="decline-message"
                rows={4}
                aria-describedby="decline-message-help"
                aria-invalid={errors.message ? true : undefined}
                className="border-input bg-card focus-visible:ring-ring aria-invalid:border-destructive w-full rounded-md border px-3 py-2 text-start outline-none focus-visible:ring-3"
                {...register("message")}
              />
              {errors.message?.message && (
                <p className="text-destructive text-sm">
                  {t(errors.message.message)}
                </p>
              )}
              <Button
                type="submit"
                variant="destructive"
                size="lg"
                className="self-start"
                disabled={busy}
              >
                {t("review.record.decline")}
              </Button>
            </form>
          )}
          <CandidateMatchesPanel recordId={candidate.id} />
          {hasScheduling && (
            <div id={SCHEDULING_ANCHOR} className="scroll-mt-20">
              <AdminSchedulingPanel
                recordId={candidate.id}
                lifecycleState={state}
              />
            </div>
          )}
        </div>
        <aside className="flex flex-col gap-4 lg:sticky lg:top-20">
          <section
            aria-labelledby="record-actions"
            className="bg-card border-brand/30 flex flex-col gap-3 rounded-lg border p-4"
          >
            <h2 id="record-actions" className="font-semibold">
              {t("review.record.actions")}
            </h2>
            {actionError ? (
              <p role="alert" className="text-destructive text-sm">
                {t(actionErrorKey(actionError))}
              </p>
            ) : null}
            {state === "Registered" && (
              <Button
                variant="brand"
                size="lg"
                disabled={busy}
                onClick={() =>
                  void moveToReview.mutateAsync().catch(() => undefined)
                }
              >
                {t("review.record.moveToReview")}
              </Button>
            )}
            {state === "One_on_One_Scheduled" && (
              <Button
                variant="brand"
                size="lg"
                disabled={busy}
                onClick={() =>
                  void approve.mutateAsync().catch(() => undefined)
                }
              >
                {t("review.record.approve")}
              </Button>
            )}
            {state !== "Registered" && state !== "One_on_One_Scheduled" && (
              <p className="text-muted-foreground text-sm">
                {t("review.record.noActions")}
              </p>
            )}
          </section>
          <JobAlertAdminCard recordId={candidate.id} />
          <nav
            aria-labelledby="record-links"
            className="bg-card flex flex-col gap-3 rounded-lg border p-4"
          >
            <h2 id="record-links" className="font-semibold">
              {t("review.record.goTo")}
            </h2>
            <Link
              to={adminCandidateFilePath(candidate.id)}
              className={quickLink}
            >
              <FolderOpen aria-hidden="true" className="size-4" />
              {t("file.openFile")}
            </Link>
            {hasScheduling && (
              <Link
                to={`${adminCandidatePath(candidate.id)}#${SCHEDULING_ANCHOR}`}
                className={quickLink}
              >
                <CalendarClock aria-hidden="true" className="size-4" />
                {t("review.record.schedulingLink")}
              </Link>
            )}
            <Link
              to={`${adminCandidateFilePath(candidate.id)}#${THREADS_ANCHOR}`}
              className={quickLink}
            >
              <MessagesSquare aria-hidden="true" className="size-4" />
              {t("review.record.threadLink")}
            </Link>
          </nav>
        </aside>
      </div>
    </Page>
  );
}

export default AdminCandidateRecordPage;
