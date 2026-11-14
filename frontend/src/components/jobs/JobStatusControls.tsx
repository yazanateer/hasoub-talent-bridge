import { useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import type { JobStatus } from "@/lib/jobs/jobsApi";

const ACTION_LABEL: Record<JobStatus, string> = {
  Open: "jobs.actions.resume",
  Paused: "jobs.actions.pause",
  Closed: "jobs.actions.close",
};

interface JobStatusControlsProps {
  /** The server-computed targets for this job's status (design D7). */
  allowed: readonly JobStatus[];
  pending?: boolean;
  onChange: (target: JobStatus) => void;
}

/**
 * One control per transition the server says is allowed, and nothing else
 * (18.6). Closing asks for confirmation because Closed is terminal.
 */
export function JobStatusControls({
  allowed,
  pending = false,
  onChange,
}: JobStatusControlsProps) {
  const { t } = useTranslation();
  const [confirmingClose, setConfirmingClose] = useState(false);

  if (allowed.length === 0) return null;

  if (confirmingClose) {
    return (
      <div className="flex flex-wrap items-center gap-2" role="group">
        <p className="text-sm">{t("jobs.actions.confirmClose")}</p>
        <Button
          size="sm"
          variant="destructive"
          disabled={pending}
          onClick={() => {
            setConfirmingClose(false);
            onChange("Closed");
          }}
        >
          {t("jobs.actions.close")}
        </Button>
        <Button
          size="sm"
          variant="outline"
          onClick={() => setConfirmingClose(false)}
        >
          {t("jobs.actions.cancel")}
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-wrap gap-2" role="group">
      {allowed.map((target) => (
        <Button
          key={target}
          size="sm"
          variant={target === "Closed" ? "destructive" : "outline"}
          disabled={pending}
          data-target={target}
          onClick={() =>
            target === "Closed" ? setConfirmingClose(true) : onChange(target)
          }
        >
          {t(ACTION_LABEL[target])}
        </Button>
      ))}
    </div>
  );
}
