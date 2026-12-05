import { useTranslation } from "react-i18next";

import type { FieldDiff, FieldValue } from "@/lib/externalJobs/externalJobsApi";

function Value({ value }: { value: FieldValue }) {
  const { t } = useTranslation();
  if (value === null || (Array.isArray(value) && value.length === 0)) {
    return (
      <span className="text-muted-foreground">
        {t("externalJobs.detail.noValue")}
      </span>
    );
  }
  if (Array.isArray(value)) {
    return (
      <ul className="flex flex-wrap gap-1">
        {value.map((item, index) => (
          <li
            key={`${item}-${index}`}
            dir="auto"
            className="bg-muted rounded-full px-2 py-0.5 text-xs"
          >
            {item}
          </li>
        ))}
      </ul>
    );
  }
  return (
    <span dir="auto" className="break-words whitespace-pre-wrap">
      {value}
    </span>
  );
}

/** One changed field: its name, the value before and the value after, as text (13.4). */
export function NormalizedFieldDiff({ diff }: { diff: FieldDiff }) {
  const { t } = useTranslation();
  return (
    <div
      data-testid="field-diff"
      className="grid gap-2 border-b py-3 last:border-0 md:grid-cols-[10rem_minmax(0,1fr)_minmax(0,1fr)]"
    >
      <span className="text-sm font-medium">
        {t(`externalJobs.fields.${diff.field}`, { defaultValue: diff.field })}
      </span>
      <div className="flex flex-col gap-1 text-sm">
        <span className="text-muted-foreground text-xs">
          {t("externalJobs.detail.before")}
        </span>
        <Value value={diff.before} />
      </div>
      <div className="flex flex-col gap-1 text-sm">
        <span className="text-muted-foreground text-xs">
          {t("externalJobs.detail.after")}
        </span>
        <Value value={diff.after} />
      </div>
    </div>
  );
}
