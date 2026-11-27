import { useTranslation } from "react-i18next";

import type { CandidateRecord } from "@/lib/candidates/candidatesApi";

const PROFILE_FIELDS = [
  "full_name",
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

/** Profile, lifecycle status and decline message of a candidate file. */
export function FileSections({ record }: { record: CandidateRecord }) {
  const { t } = useTranslation();
  const state = record.lifecycle_state;
  return (
    <>
      <section className="flex flex-col gap-2">
        <h2 className="text-lg font-semibold">{t("file.sections.profile")}</h2>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2">
          {PROFILE_FIELDS.map((field) => {
            const value = record[field];
            const text = Array.isArray(value) ? value.join(", ") : value;
            return text === null || text === undefined || text === "" ? null : (
              <div key={field} className="contents">
                <dt className="font-medium">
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
      </section>
      <p>
        <span className="font-medium">{t("file.sections.status")}</span>{" "}
        <span data-testid="file-lifecycle-state">
          {t(`candidate.states.${state}`)}
        </span>
      </p>
      {state === "Declined" && record.decline_message && (
        <section className="flex flex-col gap-1 rounded-lg border p-4">
          <h2 className="font-semibold">{t("file.sections.declineMessage")}</h2>
          <p dir="auto" className="text-start whitespace-pre-line">
            {record.decline_message}
          </p>
        </section>
      )}
    </>
  );
}
