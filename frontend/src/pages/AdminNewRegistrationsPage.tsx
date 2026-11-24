import {
  type InfiniteData,
  useMutation,
  useQueryClient,
} from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { BidiText } from "@/components/BidiText";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { type Column, DataTable } from "@/components/patterns/DataTable";
import {
  EmptyState,
  ErrorState,
  LoadingState,
} from "@/components/patterns/PageStates";
import { StatusBadge } from "@/components/patterns/StatusBadge";
import { TableLink } from "@/components/patterns/TableLink";
import { useToast } from "@/components/patterns/toastContext";
import { Button, buttonVariants } from "@/components/ui/button";
import {
  type CandidatePageAdmin,
  type CandidateRecordAdmin,
  moveToReview,
} from "@/lib/candidates/adminApi";
import {
  errorBody,
  LIFECYCLE_STATES,
  type LifecycleState,
} from "@/lib/candidates/candidatesApi";
import {
  ADMIN_REVIEW_QUEUE_PATH,
  adminCandidatePath,
} from "@/lib/candidates/paths";
import { REVIEW_QUEUE_QUERY_KEY } from "@/lib/candidates/useAdminReview";
import {
  candidateListQueryKey,
  NEW_REGISTRATIONS_COUNT_QUERY_KEY,
  useCandidatePage,
} from "@/lib/candidates/useCandidateDirectory";
import { useFormatDateTime } from "@/lib/candidateFile/useFormatDateTime";

const FILTERS = { state: "Registered" } as const;

function isLifecycleState(value: unknown): value is LifecycleState {
  return (LIFECYCLE_STATES as readonly unknown[]).includes(value);
}

/**
 * HL_Admin list of Registered candidates with a per-row "Move to review"
 * (requirement 6). List pattern; the transition rule stays in the service.
 */
export function AdminNewRegistrationsPage() {
  const { t } = useTranslation();
  const formatDateTime = useFormatDateTime();
  const queryClient = useQueryClient();
  const toast = useToast();
  const list = useCandidatePage(FILTERS);
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set());

  const listKey = candidateListQueryKey(FILTERS);

  const move = useMutation({
    mutationFn: (record: CandidateRecordAdmin) => moveToReview(record.id),
    onMutate: (record) => {
      setPending((current) => new Set(current).add(record.id));
    },
    onSettled: (_data, _error, record) => {
      setPending((current) => {
        const next = new Set(current);
        next.delete(record.id);
        return next;
      });
    },
    onSuccess: (_updated, record) => {
      queryClient.setQueryData<InfiniteData<CandidatePageAdmin>>(
        listKey,
        (data) =>
          data && {
            ...data,
            pages: data.pages.map((page) => ({
              ...page,
              items: page.items.filter((item) => item.id !== record.id),
              total: Math.max(0, page.total - 1),
            })),
          },
      );
      queryClient.setQueryData<number>(
        NEW_REGISTRATIONS_COUNT_QUERY_KEY,
        (n) => (n === undefined ? n : Math.max(0, n - 1)),
      );
      void queryClient.invalidateQueries({
        queryKey: NEW_REGISTRATIONS_COUNT_QUERY_KEY,
      });
      void queryClient.invalidateQueries({ queryKey: REVIEW_QUEUE_QUERY_KEY });
      toast({
        message: t("registrations.moved", { name: record.full_name }),
        action: (
          <Link
            to={ADMIN_REVIEW_QUEUE_PATH}
            className="text-brand text-sm font-medium underline-offset-4 hover:underline"
          >
            {t("registrations.openQueue")}
          </Link>
        ),
      });
    },
    onError: (error, record) => {
      const body = errorBody(error);
      if (
        body?.code === "transition_not_permitted" &&
        isLifecycleState(body.current_status)
      ) {
        toast({
          tone: "error",
          message: (
            <span className="flex flex-wrap items-center gap-2">
              {t("registrations.changed", { name: record.full_name })}
              <StatusBadge
                kind="lifecycle"
                value={body.current_status}
                testId="changed-status"
              />
            </span>
          ),
        });
        void queryClient.invalidateQueries({ queryKey: listKey });
        void queryClient.invalidateQueries({
          queryKey: NEW_REGISTRATIONS_COUNT_QUERY_KEY,
        });
      } else {
        toast({
          tone: "error",
          message: t("registrations.failed", { name: record.full_name }),
        });
      }
    },
  });

  const records = list.data?.pages.flatMap((page) => page.items) ?? [];
  const total = list.data?.pages.at(-1)?.total;
  const notProvided = (
    <span className="text-muted-foreground">{t("common.notProvided")}</span>
  );

  const columns: Column<CandidateRecordAdmin>[] = [
    {
      id: "name",
      header: t("registrations.columns.name"),
      cell: (record) => (
        <TableLink to={adminCandidatePath(record.id)}>
          <BidiText>{record.full_name}</BidiText>
        </TableLink>
      ),
    },
    {
      id: "location",
      header: t("registrations.columns.location"),
      cell: (record) =>
        record.location ? <BidiText>{record.location}</BidiText> : notProvided,
    },
    {
      id: "years",
      header: t("registrations.columns.years"),
      cell: (record) =>
        record.years_experience === null ||
        record.years_experience === undefined
          ? notProvided
          : record.years_experience,
    },
    {
      id: "registered",
      header: t("registrations.columns.registered"),
      cell: (record) => (
        <time dateTime={record.created_at}>
          {formatDateTime(record.created_at)}
        </time>
      ),
    },
    {
      id: "status",
      header: t("registrations.columns.status"),
      cell: (record) => (
        <StatusBadge kind="lifecycle" value={record.lifecycle_state} />
      ),
    },
    {
      id: "actions",
      header: t("registrations.columns.actions"),
      cell: (record) => {
        const isPending = pending.has(record.id);
        return (
          <Button
            type="button"
            variant="outline"
            disabled={isPending}
            onClick={() => move.mutate(record)}
          >
            {isPending ? t("registrations.moving") : t("registrations.move")}
          </Button>
        );
      },
    },
  ];

  return (
    <Page>
      <PageHeader
        title={t("registrations.title")}
        description={t("registrations.description")}
        meta={
          total !== undefined && total > 0 ? (
            <span className="tabular-nums">
              {t("registrations.count", { count: total })}
            </span>
          ) : undefined
        }
      />
      {list.isPending ? (
        <LoadingState />
      ) : list.isError ? (
        <ErrorState
          message={t("registrations.loadError")}
          onRetry={() => void list.refetch()}
        />
      ) : records.length === 0 ? (
        <EmptyState
          testId="registrations-empty"
          title={t("registrations.empty")}
          description={t("registrations.emptyBody")}
          action={
            <Link
              to={ADMIN_REVIEW_QUEUE_PATH}
              className={buttonVariants({ variant: "outline" })}
            >
              {t("registrations.openQueue")}
            </Link>
          }
        />
      ) : (
        <>
          <DataTable
            caption={t("registrations.caption")}
            columns={columns}
            rows={records}
            rowKey={(record) => record.id}
            rowTestId="registration-row"
          />
          {list.hasNextPage && (
            <Button
              type="button"
              variant="outline"
              className="self-start"
              disabled={list.isFetchingNextPage}
              onClick={() => void list.fetchNextPage()}
            >
              {list.isFetchingNextPage
                ? t("common.loading")
                : t("common.loadMore")}
            </Button>
          )}
        </>
      )}
    </Page>
  );
}

export default AdminNewRegistrationsPage;
