import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { NormalizedFieldDiff } from "@/components/externalJobs/NormalizedFieldDiff";
import { Panel } from "@/components/patterns/Panel";
import type { FieldDiff } from "@/lib/externalJobs/externalJobsApi";

/** The differences of a change review against one baseline (13.4, 24.2). */
export function MaterialChangeDiff({
  title,
  diffs,
  testId,
}: {
  title: ReactNode;
  diffs: readonly FieldDiff[];
  testId?: string;
}) {
  const { t } = useTranslation();
  return (
    <Panel title={title} testId={testId}>
      {diffs.length === 0 ? (
        <p className="text-muted-foreground text-sm">
          {t("externalJobs.detail.noDifferences")}
        </p>
      ) : (
        <div>
          {diffs.map((diff) => (
            <NormalizedFieldDiff key={diff.field} diff={diff} />
          ))}
        </div>
      )}
    </Panel>
  );
}
