import { zodResolver } from "@hookform/resolvers/zod";
import { useForm } from "react-hook-form";
import { useTranslation } from "react-i18next";
import { Link, useParams } from "react-router";
import { z } from "zod";

import { CandidateMatchesPanel } from "@/components/CandidateMatchesPanel";
import { AdminSchedulingPanel } from "@/components/scheduling/AdminSchedulingPanel";
import { Button } from "@/components/ui/button";
import { errorBody } from "@/lib/candidates/candidatesApi";
import {
  ADMIN_REVIEW_QUEUE_PATH,
  adminCandidateFilePath,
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

  if (record.isPending) {
    return (
      <p role="status" className="p-6">
        {t("common.loading")}
      </p>
    );
  }
  if (record.isError) {
    return (
      <p role="alert" className="text-destructive p-6">
        {t(actionErrorKey(record.error))}
      </p>
    );
  }

  const candidate = record.data;
  const state = candidate.lifecycle_state;
  const busy = moveToReview.isPending || approve.isPending || decline.isPending;
  const actionError = moveToReview.error ?? approve.error ?? decline.error;
  const onDecline = handleSubmit((values) =>
    decline.mutateAsync(values.message).catch(() => undefined),
  );

  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-6 p-6">
      <Link
        to={ADMIN_REVIEW_QUEUE_PATH}
        className="text-primary underline-offset-4 hover:underline"
      >
        {t("review.record.back")}
      </Link>
      <div className="flex flex-col gap-2">
        <h1 className="text-2xl font-semibold">{candidate.full_name}</h1>
        <p>
          <span className="font-medium">{t("candidate.profile.status")}</span>{" "}
          <span data-testid="lifecycle-state">
            {t(`candidate.states.${state}`)}
          </span>
        </p>
        <Link
          to={adminCandidateFilePath(candidate.id)}
          className="text-primary underline-offset-4 hover:underline"
        >
          {t("file.openFile")}
        </Link>
      </div>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-2">
        {PROFILE_FIELDS.map((field) => {
          const value = candidate[field];
          const text = Array.isArray(value) ? value.join(", ") : value;
          return text === null || text === undefined || text === "" ? null : (
            <div key={field} className="contents">
              <dt className="font-medium">{t(`candidate.fields.${field}`)}</dt>
              <dd className="text-start whitespace-pre-line">{text}</dd>
            </div>
          );
        })}
      </dl>
      {state === "Declined" && candidate.decline_message && (
        <section className="flex flex-col gap-1 rounded-lg border p-4">
          <h2 className="font-semibold">{t("review.record.declineMessage")}</h2>
          <p className="whitespace-pre-line">{candidate.decline_message}</p>
        </section>
      )}
      {actionError ? (
        <p role="alert" className="text-destructive text-sm">
          {t(actionErrorKey(actionError))}
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {state === "Registered" && (
          <Button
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
            disabled={busy}
            onClick={() => void approve.mutateAsync().catch(() => undefined)}
          >
            {t("review.record.approve")}
          </Button>
        )}
      </div>
      {(state === "Under_Review" || state === "One_on_One_Scheduled") && (
        <form
          noValidate
          onSubmit={onDecline}
          className="flex flex-col gap-2 rounded-lg border p-4"
        >
          <label htmlFor="decline-message" className="font-semibold">
            {t("review.record.declineLabel")}
          </label>
          <p className="text-muted-foreground text-sm">
            {t("review.record.declineHint")}
          </p>
          <textarea
            id="decline-message"
            rows={4}
            aria-invalid={errors.message ? true : undefined}
            className="border-input bg-background focus-visible:ring-ring/50 aria-invalid:border-destructive w-full rounded-lg border px-3 py-2 text-start outline-none focus-visible:ring-3"
            {...register("message")}
          />
          {errors.message?.message && (
            <p className="text-destructive text-sm">
              {t(errors.message.message)}
            </p>
          )}
          <Button type="submit" variant="destructive" disabled={busy}>
            {t("review.record.decline")}
          </Button>
        </form>
      )}
      <CandidateMatchesPanel recordId={candidate.id} />
      {state !== "Registered" && (
        <AdminSchedulingPanel recordId={candidate.id} lifecycleState={state} />
      )}
    </main>
  );
}

export default AdminCandidateRecordPage;
