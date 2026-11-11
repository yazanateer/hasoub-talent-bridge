import { useTranslation } from "react-i18next";
import { Link } from "react-router";

import {
  ADMIN_DELETION_REQUESTS_PATH,
  ADMIN_REVIEW_QUEUE_PATH,
} from "@/lib/candidates/paths";
import { ADMIN_SEARCH_PATH } from "@/lib/matching/paths";

/** Placeholder for the HL_Admin area; admin features arrive in later specs. */
export function AdminPage() {
  const { t } = useTranslation();
  return (
    <main className="mx-auto flex min-h-screen max-w-2xl flex-col gap-2 p-6">
      <h1 className="text-2xl font-semibold">{t("admin.title")}</h1>
      <p className="text-muted-foreground">{t("admin.body")}</p>
      <Link
        to={ADMIN_REVIEW_QUEUE_PATH}
        className="text-primary underline-offset-4 hover:underline"
      >
        {t("review.queue.title")}
      </Link>
      <Link
        to={ADMIN_DELETION_REQUESTS_PATH}
        className="text-primary underline-offset-4 hover:underline"
      >
        {t("deletion.admin.link")}
      </Link>
      <Link
        to={ADMIN_SEARCH_PATH}
        className="text-primary underline-offset-4 hover:underline"
      >
        {t("matching.search.title")}
      </Link>
    </main>
  );
}

export default AdminPage;
