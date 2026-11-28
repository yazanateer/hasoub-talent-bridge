import type { useTranslation } from "react-i18next";

import { LIFECYCLE_STATES } from "@/lib/candidates/candidatesApi";
import type {
  ApplicationStatusCounts,
  CandidateAnalytics,
} from "@/lib/dashboard/types";

export interface Bar {
  key: string;
  label: string;
  value: number;
}

type TFunction = ReturnType<typeof useTranslation>["t"];

/** The rows each panel renders; the CSV export serialises exactly these (6.7). */
export function stateBars(t: TFunction, data: CandidateAnalytics): Bar[] {
  return LIFECYCLE_STATES.map((state) => ({
    key: state,
    label: t(`candidate.states.${state}`),
    value: data.by_state[state] ?? 0,
  }));
}

export function applicationBars(
  t: TFunction,
  data: ApplicationStatusCounts,
): Bar[] {
  const entries = [
    ...Object.entries(data.active),
    ...Object.entries(data.closed),
  ] as [string, number][];
  return [
    ...entries.map(([status, value]) => ({
      key: status,
      label: t(`applications.status.${status}`),
      value,
    })),
    { key: "Stale", label: t("applications.status.Stale"), value: data.stale },
  ];
}

export function monthBars(data: CandidateAnalytics): Bar[] {
  return data.placed_per_month.map((month) => ({
    key: month.month,
    label: month.month,
    value: month.placed,
  }));
}
