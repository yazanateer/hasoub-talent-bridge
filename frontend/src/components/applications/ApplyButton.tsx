import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { applicationErrorKey } from "@/lib/applications/errors";
import { safeHttpUrl } from "@/lib/applications/links";
import { useApply } from "@/lib/applications/useCandidateApplications";

interface ApplyButtonProps {
  jobId: string;
  /**
   * True once the Candidate has an application for the job. The button is then
   * hidden, but a message or fallback link from the Apply just made stays.
   */
  applied?: boolean;
}

/**
 * Apply: records Interested on the Platform, then sends the Candidate to the
 * company's site in a new tab. The Candidate stays on the Platform.
 *
 * The blank tab is opened synchronously in the click handler and navigated only
 * after the server confirms, because browsers block a tab opened later. On any
 * failure the tab is closed and never navigated. A blocked tab falls back to a
 * normal link.
 */
export function ApplyButton({ jobId, applied = false }: ApplyButtonProps) {
  const { t } = useTranslation();
  const apply = useApply();
  const [errorKey, setErrorKey] = useState<string | null>(null);
  const [blockedLink, setBlockedLink] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const onClick = () => {
    setErrorKey(null);
    setBlockedLink(null);
    const tab = window.open("about:blank", "_blank");
    apply.mutate(jobId, {
      onSuccess: (result) => {
        const link = safeHttpUrl(result.application_link);
        if (link === null || !result.job_is_open) {
          tab?.close();
          setErrorKey(
            link === null
              ? "applications.errors.invalidLink"
              : "applications.jobClosed",
          );
          return;
        }
        setDone(true);
        if (tab) {
          tab.opener = null;
          tab.location.href = link;
        } else {
          setBlockedLink(link);
        }
      },
      onError: (error) => {
        tab?.close();
        setErrorKey(applicationErrorKey(error));
      },
    });
  };

  return (
    <div className="flex flex-col items-start gap-2">
      {!applied && (
        <Button disabled={apply.isPending} onClick={onClick}>
          {apply.isPending
            ? t("applications.applying")
            : t("applications.apply")}
        </Button>
      )}
      {done && (
        <p role="status" className="text-muted-foreground text-sm">
          {t("applications.applied")}
        </p>
      )}
      {blockedLink && (
        <p className="text-sm">
          {t("applications.popupBlocked")}{" "}
          <a
            href={blockedLink}
            target="_blank"
            rel="noopener noreferrer"
            className="text-primary underline underline-offset-4"
          >
            {t("applications.openLink")}
          </a>
        </p>
      )}
      {errorKey && (
        <p role="alert" className="text-destructive text-sm">
          {t(errorKey)}
        </p>
      )}
    </div>
  );
}
