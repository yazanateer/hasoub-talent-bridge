import {
  Briefcase,
  CalendarClock,
  ChartColumn,
  ClipboardCheck,
  Columns3,
  FileText,
  FolderOpen,
  GraduationCap,
  HandHelping,
  House,
  type LucideIcon,
  MessagesSquare,
  Rss,
  Search,
  Send,
  Table2,
  Sparkles,
  Trash2,
  UserCheck,
  UserPlus,
  UserRound,
  Users,
} from "lucide-react";

import {
  ADMIN_APPLICATIONS_PATH,
  CANDIDATE_APPLICATIONS_PATH,
} from "@/lib/applications/paths";
import type { Role } from "@/lib/auth/authApi";
import type { LifecycleState } from "@/lib/candidates/candidatesApi";
import {
  ADMIN_CANDIDATES_PATH,
  ADMIN_DELETION_REQUESTS_PATH,
  ADMIN_NEW_REGISTRATIONS_PATH,
  ADMIN_REVIEW_QUEUE_PATH,
  CANDIDATE_CV_PATH,
  CANDIDATE_FILE_PATH,
  CANDIDATE_PROFILE_PATH,
} from "@/lib/candidates/paths";
import {
  ADMIN_ANALYTICS_PATH,
  ADMIN_JOBS_OVERVIEW_PATH,
  ADMIN_PIPELINE_PATH,
} from "@/lib/dashboard/paths";
import { ADMIN_EXTERNAL_JOBS_PATH } from "@/lib/externalJobs/paths";
import { ADMIN_SKILLS_PATH, CANDIDATE_SKILLS_PATH } from "@/lib/insights/paths";
import {
  ADMIN_JOBS_PATH,
  CANDIDATE_JOBS_PATH,
  REFERRER_JOBS_PATH,
} from "@/lib/jobs/paths";
import {
  ADMIN_SEARCH_PATH,
  CANDIDATE_MATCHES_PATH,
} from "@/lib/matching/paths";
import {
  ADMIN_REFERRALS_PATH,
  CANDIDATE_REFERRALS_PATH,
  REFERRER_REFERRALS_PATH,
} from "@/lib/referrals/paths";
import type { ApprovalState } from "@/lib/referrers/referrersApi";
import {
  ADMIN_REFERRERS_PATH,
  REFERRER_PROFILE_PATH,
} from "@/lib/referrers/paths";
import { ROLE_HOME_PATH } from "@/lib/routes/access";
import { ADMIN_HOME_PATH } from "@/lib/routes/routes";
import {
  ADMIN_SCHEDULING_PATH,
  CANDIDATE_SCHEDULING_PATH,
} from "@/lib/scheduling/paths";
import {
  CANDIDATE_THREADS_PATH,
  REFERRER_THREADS_PATH,
} from "@/lib/threads/paths";

export interface NavEntryDef {
  id: string;
  labelKey: string;
  to: string;
  icon: LucideIcon;
  /** The server-enforced condition under which the destination is usable. */
  availability?: "candidateBrowsing" | "referrerApproved";
  badge?: "newRegistrations" | "externalReview";
}

const entry = (
  id: string,
  to: string,
  icon: LucideIcon,
  extra: Partial<NavEntryDef> = {},
): NavEntryDef => ({ id, labelKey: `nav.${id}`, to, icon, ...extra });

/**
 * The only mapping from Role to navigation entries, in the order of
 * requirements 8.2-8.4. The pipeline, jobs overview and analytics entries come
 * from admin-dashboard-and-analytics, which amends 8.14.
 */
export const NAV_BY_ROLE: Record<Role, readonly NavEntryDef[]> = {
  Candidate: [
    entry("candidate.home", ROLE_HOME_PATH, House),
    entry("candidate.profile", CANDIDATE_PROFILE_PATH, UserRound),
    entry("candidate.file", CANDIDATE_FILE_PATH, FolderOpen),
    entry("candidate.cv", CANDIDATE_CV_PATH, FileText),
    entry("candidate.jobs", CANDIDATE_JOBS_PATH, Briefcase, {
      availability: "candidateBrowsing",
    }),
    entry("candidate.applications", CANDIDATE_APPLICATIONS_PATH, Send, {
      availability: "candidateBrowsing",
    }),
    entry("candidate.referrals", CANDIDATE_REFERRALS_PATH, HandHelping),
    entry("candidate.matches", CANDIDATE_MATCHES_PATH, Sparkles),
    entry("candidate.skills", CANDIDATE_SKILLS_PATH, GraduationCap),
    entry("candidate.scheduling", CANDIDATE_SCHEDULING_PATH, CalendarClock),
    entry("candidate.threads", CANDIDATE_THREADS_PATH, MessagesSquare),
  ],
  HL_Admin: [
    entry("admin.home", ADMIN_HOME_PATH, House),
    entry("admin.pipeline", ADMIN_PIPELINE_PATH, Columns3),
    entry("admin.new-registrations", ADMIN_NEW_REGISTRATIONS_PATH, UserPlus, {
      badge: "newRegistrations",
    }),
    entry("admin.review", ADMIN_REVIEW_QUEUE_PATH, ClipboardCheck),
    entry("admin.candidates", ADMIN_CANDIDATES_PATH, Users),
    entry("admin.scheduling", ADMIN_SCHEDULING_PATH, CalendarClock),
    entry("admin.jobs", ADMIN_JOBS_PATH, Briefcase),
    entry("admin.jobs-overview", ADMIN_JOBS_OVERVIEW_PATH, Table2),
    // external-job-feed 17.3: the badge is the Review_Queue count (24.1).
    entry("admin.external-jobs", ADMIN_EXTERNAL_JOBS_PATH, Rss, {
      badge: "externalReview",
    }),
    entry("admin.referrers", ADMIN_REFERRERS_PATH, UserCheck),
    entry("admin.applications", ADMIN_APPLICATIONS_PATH, Send),
    entry("admin.referrals", ADMIN_REFERRALS_PATH, HandHelping),
    entry("admin.search", ADMIN_SEARCH_PATH, Search),
    entry("admin.skills", ADMIN_SKILLS_PATH, GraduationCap),
    entry("admin.analytics", ADMIN_ANALYTICS_PATH, ChartColumn),
    entry("admin.deletion-requests", ADMIN_DELETION_REQUESTS_PATH, Trash2),
  ],
  Referrer: [
    entry("referrer.home", ROLE_HOME_PATH, House),
    entry("referrer.profile", REFERRER_PROFILE_PATH, UserRound),
    entry("referrer.jobs", REFERRER_JOBS_PATH, Briefcase, {
      availability: "referrerApproved",
    }),
    entry("referrer.referrals", REFERRER_REFERRALS_PATH, HandHelping),
    entry("referrer.threads", REFERRER_THREADS_PATH, MessagesSquare),
  ],
};

/**
 * Facts the server already enforces. `undefined` means "still loading": the
 * entry is then shown as available. `null` means "no record / no profile".
 */
export interface NavContext {
  candidateState?: LifecycleState | null;
  referrerApproval?: ApprovalState | null;
  newRegistrations?: number;
  externalReview?: number;
}

export interface NavItem extends NavEntryDef {
  unavailableReasonKey?: string;
  badgeText?: string;
}

/** Badge text: none for 0, the number for 1-99, "99+" above (requirement 6.7). */
export function formatBadge(count: number | undefined): string | undefined {
  if (count === undefined || count <= 0) return undefined;
  return count > 99 ? "99+" : String(count);
}

function unavailableReason(
  def: NavEntryDef,
  ctx: NavContext,
): string | undefined {
  if (def.availability === "candidateBrowsing") {
    // job-service and application-service allow only Approved_Active.
    if (ctx.candidateState === undefined) return undefined;
    return ctx.candidateState === "Approved_Active"
      ? undefined
      : "nav.unavailable.candidateBrowsing";
  }
  if (def.availability === "referrerApproved") {
    if (ctx.referrerApproval === undefined) return undefined;
    return ctx.referrerApproval === "Approved"
      ? undefined
      : "nav.unavailable.referrerApproval";
  }
  return undefined;
}

/**
 * The entries for a Role. Context never removes or reorders entries; it only
 * marks them unavailable or adds a badge (requirements 8.1-8.6).
 */
export function buildNav(role: Role, ctx: NavContext): NavItem[] {
  return NAV_BY_ROLE[role].map((def) => {
    const item: NavItem = { ...def };
    const reason = unavailableReason(def, ctx);
    if (reason) item.unavailableReasonKey = reason;
    if (def.badge) {
      const text = formatBadge(ctx[def.badge]);
      if (text) item.badgeText = text;
    }
    return item;
  });
}
