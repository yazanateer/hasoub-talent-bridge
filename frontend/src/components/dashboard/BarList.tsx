import { useTranslation } from "react-i18next";

import type { Bar } from "@/lib/dashboard/analyticsRows";

/**
 * A chart as a list of bars with the number printed on each, plus a visually
 * hidden table with the same rows; nothing depends on colour
 * (admin-dashboard-and-analytics NFR 4.1).
 */
export function BarList({
  bars,
  caption,
  labelHeader,
  valueHeader,
  testId,
}: {
  bars: readonly Bar[];
  caption: string;
  labelHeader: string;
  valueHeader: string;
  testId: string;
}) {
  const { i18n } = useTranslation();
  const max = Math.max(1, ...bars.map((bar) => bar.value));
  const number = new Intl.NumberFormat(i18n.language);
  return (
    <div data-testid={testId}>
      <ul aria-hidden="true" className="flex flex-col gap-2">
        {bars.map((bar) => (
          <li
            key={bar.key}
            className="grid grid-cols-[minmax(0,8rem)_minmax(0,1fr)] items-center gap-3 text-sm"
          >
            <span className="truncate">{bar.label}</span>
            <span className="flex items-center gap-2">
              <span
                className="bg-primary h-3 rounded-sm"
                style={{ inlineSize: `${(bar.value / max) * 100}%` }}
              />
              <span className="font-medium tabular-nums">
                {number.format(bar.value)}
              </span>
            </span>
          </li>
        ))}
      </ul>
      <table className="sr-only">
        <caption>{caption}</caption>
        <thead>
          <tr>
            <th scope="col">{labelHeader}</th>
            <th scope="col">{valueHeader}</th>
          </tr>
        </thead>
        <tbody>
          {bars.map((bar) => (
            <tr key={bar.key}>
              <th scope="row">{bar.label}</th>
              <td>{number.format(bar.value)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
