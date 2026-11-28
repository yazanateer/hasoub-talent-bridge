/**
 * CSV for the Analytics_View export (admin-dashboard-and-analytics 6.7, 6.10).
 *
 * A cell starting with `=`, `+`, `-` or `@` is prefixed with `'` so a
 * spreadsheet never runs it as a formula; cells with a comma, quote or line
 * break are quoted; the file starts with a UTF-8 byte-order mark so Excel shows
 * Arabic and Hebrew correctly.
 */
export const BOM = "﻿";
const FORMULA_START = /^[=+\-@]/;
const NEEDS_QUOTES = /[",\r\n]/;

export function neutralise(cell: string): string {
  return FORMULA_START.test(cell) ? `'${cell}` : cell;
}

function quote(cell: string): string {
  return NEEDS_QUOTES.test(cell) ? `"${cell.replaceAll('"', '""')}"` : cell;
}

export function toCsv(rows: readonly (readonly string[])[]): string {
  return (
    BOM +
    rows
      .map((row) => row.map((cell) => quote(neutralise(cell))).join(","))
      .join("\r\n") +
    "\r\n"
  );
}

/** Saves the CSV through the browser; used by the "Export CSV" buttons. */
export function downloadCsv(
  filename: string,
  rows: readonly (readonly string[])[],
): void {
  const blob = new Blob([toCsv(rows)], { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}
