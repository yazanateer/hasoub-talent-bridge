import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import { adminCandidatePath } from "@/lib/candidates/paths";
import { useReviewQueue } from "@/lib/candidates/useAdminReview";

export function AdminReviewQueuePage() {
  const { t } = useTranslation();
  const queue = useReviewQueue();

  return (
    <main className="mx-auto flex min-h-screen max-w-3xl flex-col gap-6 p-6">
      <h1 className="text-2xl font-semibold">{t("review.queue.title")}</h1>
      {queue.isPending ? (
        <p role="status">{t("common.loading")}</p>
      ) : queue.isError ? (
        <p role="alert" className="text-destructive">
          {t("review.errors.generic")}
        </p>
      ) : queue.data.length === 0 ? (
        <p className="text-muted-foreground">{t("review.queue.empty")}</p>
      ) : (
        <table className="w-full text-start">
          <thead>
            <tr className="border-b">
              <th className="p-2 text-start">
                {t("candidate.fields.full_name")}
              </th>
              <th className="p-2 text-start">
                {t("candidate.fields.location")}
              </th>
              <th className="p-2 text-start">
                {t("candidate.fields.years_experience")}
              </th>
            </tr>
          </thead>
          <tbody>
            {queue.data.map((record) => (
              <tr key={record.id} className="border-b">
                <td className="p-2">
                  <Link
                    to={adminCandidatePath(record.id)}
                    className="text-primary underline-offset-4 hover:underline"
                  >
                    {record.full_name}
                  </Link>
                </td>
                <td className="p-2">{record.location}</td>
                <td className="p-2">{record.years_experience}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </main>
  );
}

export default AdminReviewQueuePage;
