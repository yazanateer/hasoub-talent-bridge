import { useTranslation } from "react-i18next";

import { BrandBand } from "@/components/layout/BrandBand";
import { Page } from "@/components/layout/Page";
import { PageHeader } from "@/components/layout/PageHeader";
import { Panel } from "@/components/patterns/Panel";
import { useSession } from "@/lib/auth/useSession";
import { useNewRegistrationsCount } from "@/lib/candidates/useCandidateDirectory";
import { useApprovalQueue } from "@/lib/referrers/useApprovalQueue";
import { usePendingOutcome } from "@/lib/scheduling/useScheduling";

interface CountView {
  key: string;
  status: "pending" | "error" | "success";
  value?: number;
}

function toView<T>(
  key: string,
  query: { isPending: boolean; isError: boolean; data: T | undefined },
  count: (data: T) => number,
): CountView {
  if (query.isPending) return { key, status: "pending" };
  if (query.isError || query.data === undefined)
    return { key, status: "error" };
  return { key, status: "success", value: count(query.data) };
}

/**
 * HL_Admin home (design 3.11): three counts from audit-free existing reads,
 * as text. No link duplicates a navigation entry (8.11); spec 11 replaces it.
 */
export function AdminPage() {
  const { t } = useTranslation();
  const { session } = useSession();
  const registrations = useNewRegistrationsCount(session?.role);
  const referrers = useApprovalQueue();
  const meetings = usePendingOutcome();

  const counts: CountView[] = [
    toView("newRegistrations", registrations, (n) => n),
    toView("pendingReferrers", referrers, (queue) => queue.length),
    toView("awaitingWriteUp", meetings, (list) => list.length),
  ];

  return (
    <>
      <BrandBand />
      <Page>
        <PageHeader title={t("admin.title")} description={t("admin.body")} />
        <Panel title={t("admin.waiting")}>
          <dl className="wide:grid-cols-3 grid gap-3">
            {counts.map(({ key, status, value }) => (
              <div
                key={key}
                data-testid={`admin-count-${key}`}
                className="bg-background flex flex-col gap-1 rounded-md border p-4"
              >
                <dt className="text-muted-foreground text-sm">
                  {t(`admin.counts.${key}`)}
                </dt>
                <dd className="text-2xl font-semibold tabular-nums">
                  {status === "pending" ? (
                    <span
                      role="status"
                      className="text-muted-foreground text-sm"
                    >
                      {t("common.loading")}
                    </span>
                  ) : status === "error" ? (
                    <span className="text-muted-foreground text-sm font-normal">
                      {t("admin.counts.unavailable")}
                    </span>
                  ) : (
                    value
                  )}
                </dd>
              </div>
            ))}
          </dl>
        </Panel>
      </Page>
    </>
  );
}

export default AdminPage;
