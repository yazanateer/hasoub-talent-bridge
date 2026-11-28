import { Download } from "lucide-react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui/button";
import { downloadCsv } from "@/lib/dashboard/csv";

/** Exports exactly the rows its panel renders (admin-dashboard-and-analytics 6.7). */
export function ExportCsvButton({
  filename,
  rows,
  disabled = false,
}: {
  filename: string;
  rows: () => string[][];
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  return (
    <Button
      variant="outline"
      size="sm"
      disabled={disabled}
      onClick={() => downloadCsv(filename, rows())}
    >
      <Download aria-hidden="true" data-icon="inline-start" />
      {t("dashboard.exportCsv")}
    </Button>
  );
}
