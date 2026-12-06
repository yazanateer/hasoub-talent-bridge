import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { CvReviewForm } from "@/components/CvReviewForm";
import { CvStatusBadge } from "@/components/CvStatusBadge";
import { CvUploadControl } from "@/components/CvUploadControl";
import { MatchIntentGate } from "@/components/MatchIntentGate";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { ErrorState, LoadingState } from "@/components/patterns/PageStates";
import { Button } from "@/components/ui/button";
import { type CvVersion, cvErrorMessage } from "@/lib/cv/cvApi";
import { CANDIDATE_PROFILE_PATH } from "@/lib/candidates/paths";
import {
  useCvDocument,
  useCvExtraction,
  useCvFileAccess,
  useRetryCvParse,
} from "@/lib/cv/useCv";
import { useCvFieldLabel } from "@/lib/cv/useCvFieldLabel";
import { CANDIDATE_MATCHES_PATH } from "@/lib/matching/paths";

function ReviewSection({ version }: { version: CvVersion }) {
  const { t } = useTranslation();
  const extraction = useCvExtraction(version.id);
  if (extraction.isPending) {
    return <p role="status">{t("common.loading")}</p>;
  }
  if (extraction.isError) {
    const { key } = cvErrorMessage(extraction.error);
    return (
      <p role="alert" className="text-destructive">
        {t(key)}
      </p>
    );
  }
  return <CvReviewForm key={version.id} extraction={extraction.data} />;
}

function FailedSection({ version }: { version: CvVersion }) {
  const { t } = useTranslation();
  const retry = useRetryCvParse(version.id);
  return (
    <section className="flex flex-col gap-2 rounded-lg border p-4">
      <p role="alert">{t("cv.failed.message")}</p>
      {retry.isError && (
        <p className="text-destructive text-sm">
          {t(cvErrorMessage(retry.error).key)}
        </p>
      )}
      <Button
        type="button"
        className="self-start"
        disabled={retry.isPending}
        onClick={() => retry.mutate()}
      >
        {retry.isPending ? t("cv.failed.retrying") : t("cv.failed.retry")}
      </Button>
    </section>
  );
}

function ConfirmedSection({ version }: { version: CvVersion }) {
  const { t } = useTranslation();
  const label = useCvFieldLabel();
  return (
    <section className="flex flex-col gap-2 rounded-lg border p-4">
      <h2 className="font-semibold">{t("cv.confirmed.title")}</h2>
      <p className="text-muted-foreground text-sm">{t("cv.confirmed.intro")}</p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
        {Object.entries(version.confirmed_facts ?? {}).map(([name, value]) => (
          <div key={name} className="contents">
            <dt className="font-medium">{label(name)}</dt>
            <dd dir="auto">{value}</dd>
          </div>
        ))}
      </dl>
      <Link
        to={CANDIDATE_MATCHES_PATH}
        className="text-brand self-start font-medium underline-offset-4 hover:underline"
      >
        {t("cv.goToMatches")}
      </Link>
    </section>
  );
}

function OriginalFileLink({ version }: { version: CvVersion }) {
  const { t } = useTranslation();
  const access = useCvFileAccess();
  return (
    <Button
      type="button"
      variant="link"
      className="self-start px-0"
      disabled={access.isPending}
      onClick={async () => {
        // The link is time-limited, so a fresh one is minted on every click.
        const { url } = await access.mutateAsync(version.id);
        window.open(url, "_blank", "noopener");
      }}
    >
      {t("cv.file.view", { name: version.original_file_name })}
    </Button>
  );
}

/** The candidate's CV: upload, parse status, review/confirm and retry (Requirement 12). */
export function CandidateCvPage() {
  return (
    <MatchIntentGate>
      <CandidateCvContent />
    </MatchIntentGate>
  );
}

function CandidateCvContent() {
  const { t } = useTranslation();
  const cv = useCvDocument();

  if (cv.isPending) {
    return (
      <Page width="form">
        <LoadingState />
      </Page>
    );
  }
  if (cv.isError) {
    return (
      <Page width="form">
        <ErrorState
          message={t(cvErrorMessage(cv.error).key)}
          onRetry={() => void cv.refetch()}
        />
      </Page>
    );
  }

  const document = cv.data;
  const current = document?.versions.find((v) => v.is_current);
  const previous = document?.versions.filter((v) => !v.is_current) ?? [];

  return (
    <Page width="form">
      <PageHeader
        title={t("cv.title")}
        description={t("cv.intro")}
        meta={
          <Link
            to={CANDIDATE_PROFILE_PATH}
            className="text-brand font-medium underline-offset-4 hover:underline"
          >
            {t("cv.backToProfile")}
          </Link>
        }
      />

      {current ? (
        <section className="bg-card wide:p-6 flex flex-col gap-3 rounded-lg border p-4">
          <CvStatusBadge status={current.parse_status} />
          <OriginalFileLink version={current} />
          {current.parse_status === "Parsed" && (
            <ReviewSection version={current} />
          )}
          {current.parse_status === "Failed" && (
            <FailedSection version={current} />
          )}
          {current.parse_status === "Confirmed" && (
            <ConfirmedSection version={current} />
          )}
        </section>
      ) : (
        <p className="text-muted-foreground">{t("cv.empty")}</p>
      )}

      <CvUploadControl hasCv={Boolean(current)} />

      {previous.length > 0 && (
        <section className="bg-card wide:p-6 flex flex-col gap-2 rounded-lg border p-4">
          <h2 className="font-semibold">{t("cv.versions.title")}</h2>
          <ul className="flex flex-col gap-1 text-sm">
            {previous.map((version) => (
              <li key={version.id}>
                {t("cv.versions.item", {
                  name: version.original_file_name,
                  status: t(`cv.status.${version.parse_status}`),
                })}
              </li>
            ))}
          </ul>
        </section>
      )}
    </Page>
  );
}

export default CandidateCvPage;
