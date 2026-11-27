import { cn } from "cn";
import type { Key, ReactNode } from "react";

export interface Column<T> {
  id: string;
  header: ReactNode;
  cell: (row: T) => ReactNode;
  className?: string;
}

interface DataTableProps<T> {
  columns: readonly Column<T>[];
  rows: readonly T[];
  rowKey: (row: T) => Key;
  /** Accessible name of the table and its scroll region. */
  caption: string;
  testId?: string;
  rowTestId?: string;
}

/**
 * The shared table: header row, row separators, start-aligned text that
 * mirrors with the document direction, and horizontal scrolling inside its
 * own region so the page body never scrolls sideways (requirements 9.3, 9.4).
 */
export function DataTable<T>({
  columns,
  rows,
  rowKey,
  caption,
  testId,
  rowTestId,
}: DataTableProps<T>) {
  return (
    <div
      role="region"
      aria-label={caption}
      tabIndex={0}
      className="bg-card focus-visible:ring-ring relative w-full overflow-x-auto rounded-lg border outline-none focus-visible:ring-3"
    >
      <table data-testid={testId} className="w-full text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="border-b">
            {columns.map((column) => (
              <th
                key={column.id}
                scope="col"
                className={cn(
                  "text-muted-foreground px-3 py-2 text-start font-medium whitespace-nowrap",
                  column.className,
                )}
              >
                {column.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr
              key={rowKey(row)}
              data-testid={rowTestId}
              className="hover:bg-muted/50 border-b last:border-0"
            >
              {columns.map((column) => (
                <td
                  key={column.id}
                  className={cn(
                    "px-3 py-2 text-start align-top tabular-nums",
                    column.className,
                  )}
                >
                  {column.cell(row)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
