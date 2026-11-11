import { useTranslation } from "react-i18next";

import { CvStatusBadge } from "@/components/CvStatusBadge";
import { Button } from "@/components/ui/button";
import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";
import type { CvVersion } from "@/lib/cv/cvApi";
import { useCvFieldLabel } from "@/lib/cv/useCvFieldLabel";

type FileCvVersion = CvVersion & { file_available?: boolean };

interface FileCvSectionProps {
  versions: FileCvVersion[];
  /** Confirmed_CV_Facts only; never an unconfirmed extraction. */
  currentFacts: Record<string, string> | null;
  /** Opens the original file; omitted where no file link is offered. */
  onOpenOriginal?: (versionId: string) => void;
  opening?: boolean;
}

/** CV versions with their Parse_Status, the confirmed facts and the original files. */
export function FileCvSection({
  versions,
  currentFacts,
  onOpenOriginal,
  opening = false,
}: FileCvSectionProps) {
  const { t } = useTranslation();
  const label = useCvFieldLabel();
  const formatDateTime = useFormatDateTime();

  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-lg font-semibold">{t("file.sections.cv")}</h2>
      {versions.length === 0 ? (
        <p>{t("file.cv.empty")}</p>
      ) : (
        <ul className="flex flex-col gap-3">
          {versions.map((version) => (
            <li
              key={version.id}
              data-testid="file-cv-version"
              className="flex flex-col gap-1 rounded-lg border p-3"
            >
              <p className="font-medium">
                <bdi>{version.original_file_name}</bdi>
                {version.is_current && (
                  <span className="text-muted-foreground ms-2 text-sm">
                    {t("file.cv.current")}
                  </span>
                )}
              </p>
              <p className="text-muted-foreground text-sm">
                {t("file.cv.uploadedAt", {
                  date: formatDateTime(version.uploaded_at),
                })}
              </p>
              <CvStatusBadge status={version.parse_status} />
              {version.file_available === false ? (
                <p className="text-muted-foreground text-sm">
                  {t("file.cv.unavailable")}
                </p>
              ) : (
                onOpenOriginal && (
                  <Button
                    type="button"
                    variant="link"
                    className="self-start px-0"
                    disabled={opening}
                    onClick={() => onOpenOriginal(version.id)}
                  >
                    {t("file.cv.openOriginal")}
                  </Button>
                )
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-col gap-1">
        <h3 className="font-semibold">{t("file.cv.facts")}</h3>
        {currentFacts && Object.keys(currentFacts).length > 0 ? (
          <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1 text-sm">
            {Object.entries(currentFacts).map(([name, value]) => (
              <div key={name} className="contents">
                <dt className="font-medium">{label(name)}</dt>
                <dd dir="auto" className="text-start">
                  {value}
                </dd>
              </div>
            ))}
          </dl>
        ) : (
          <p className="text-muted-foreground text-sm">
            {t("file.cv.noFacts")}
          </p>
        )}
      </div>
    </section>
  );
}
