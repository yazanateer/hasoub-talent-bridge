import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";

interface QueryLike<T> {
  isPending: boolean;
  isError: boolean;
  data: T | undefined;
  refetch: () => unknown;
}

/**
 * One dashboard part's loading, "unavailable" and empty states, so a failed
 * query affects its own part only (admin-dashboard-and-analytics 1.7, 1.8, 7.6).
 */
export function PartState<T>({
  query,
  isEmpty,
  empty,
  testId,
  children,
}: {
  query: QueryLike<T>;
  isEmpty: (data: T) => boolean;
  empty: string;
  testId: string;
  children: (data: T) => ReactNode;
}) {
  const { t } = useTranslation();
  if (query.isPending) return <LoadingState testId={`${testId}-loading`} />;
  if (query.isError || query.data === undefined) {
    return (
      <ErrorState
        testId={`${testId}-unavailable`}
        message={t("dashboard.unavailable")}
        onRetry={() => void query.refetch()}
      />
    );
  }
  if (isEmpty(query.data)) {
    return <EmptyState testId={`${testId}-empty`} title={empty} />;
  }
  return <>{children(query.data)}</>;
}
