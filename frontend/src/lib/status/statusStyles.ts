import {
  BadgeCheck,
  CalendarCheck,
  CalendarClock,
  CalendarX,
  CircleCheck,
  CircleDashed,
  CircleDot,
  CirclePause,
  CircleSlash,
  CircleX,
  Clock,
  FileCheck,
  FileSearch,
  FileUp,
  FileX,
  Handshake,
  Hourglass,
  LoaderCircle,
  Lock,
  type LucideIcon,
  MessagesSquare,
  Search,
  Send,
  Sparkles,
  Target,
  TrendingUp,
  Undo2,
} from "lucide-react";

import type { ApplicationStatus } from "@/lib/applications/schemas";
import type { LifecycleState } from "@/lib/candidates/candidatesApi";
import type { ParseStatus } from "@/lib/cv/cvApi";
import type { ReferralStatus } from "@/lib/referrals/schemas";
import type { JobStatus } from "@/lib/jobs/jobsApi";
import type { Band } from "@/lib/matching/matchingApi";
import type { ApprovalState } from "@/lib/referrers/referrersApi";
import type { MeetingStatus } from "@/lib/scheduling/schedulingApi";

export type Tone = "neutral" | "accent" | "positive" | "danger";
export type Emphasis = "solid" | "soft" | "outline" | "dashed";

export interface StatusStyle {
  tone: Tone;
  emphasis: Emphasis;
  icon: LucideIcon;
}

export interface StatusValues {
  lifecycle: LifecycleState;
  job: JobStatus;
  application: ApplicationStatus;
  referrer: ApprovalState;
  meeting: MeetingStatus;
  cv: ParseStatus;
  band: Band;
  referral: ReferralStatus;
}
export type StatusKind = keyof StatusValues;

type StatusMap = { [K in StatusKind]: Record<StatusValues[K], StatusStyle> };

/**
 * One style per state value (design 3.6). `Record<Enum, …>` keeps each map
 * total; within a kind no two values share a (tone, emphasis, icon) triple, and
 * the text label always carries the meaning (requirements 9.6, 10.10). Bands
 * are labels, never a verdict, so none of them uses the danger tone. The
 * positive tone marks good outcomes and live things only; values still in
 * motion keep the accent (brand-theme amendment 1).
 */
export const STATUS_STYLES: StatusMap = {
  lifecycle: {
    Registered: { tone: "neutral", emphasis: "outline", icon: CircleDot },
    Under_Review: { tone: "accent", emphasis: "soft", icon: Search },
    One_on_One_Scheduled: {
      tone: "accent",
      emphasis: "outline",
      icon: CalendarClock,
    },
    Approved_Active: { tone: "neutral", emphasis: "solid", icon: CircleCheck },
    Placed: { tone: "positive", emphasis: "solid", icon: BadgeCheck },
    Declined: { tone: "danger", emphasis: "soft", icon: CircleX },
  },
  job: {
    Open: { tone: "positive", emphasis: "soft", icon: CircleDot },
    Paused: { tone: "neutral", emphasis: "soft", icon: CirclePause },
    Closed: { tone: "neutral", emphasis: "dashed", icon: Lock },
  },
  application: {
    Interested: { tone: "neutral", emphasis: "soft", icon: CircleDashed },
    Submitted: { tone: "accent", emphasis: "soft", icon: Send },
    Interviewing: {
      tone: "accent",
      emphasis: "outline",
      icon: MessagesSquare,
    },
    Offer: { tone: "positive", emphasis: "soft", icon: Handshake },
    Hired: { tone: "positive", emphasis: "solid", icon: CircleCheck },
    Rejected: { tone: "danger", emphasis: "soft", icon: CircleX },
    Withdrawn: { tone: "neutral", emphasis: "outline", icon: Undo2 },
    Declined_By_Candidate: {
      tone: "neutral",
      emphasis: "outline",
      icon: CircleSlash,
    },
    Stale: { tone: "neutral", emphasis: "dashed", icon: Clock },
  },
  referrer: {
    Pending_Approval: { tone: "neutral", emphasis: "outline", icon: Hourglass },
    Approved: { tone: "positive", emphasis: "soft", icon: CircleCheck },
    Declined: { tone: "danger", emphasis: "soft", icon: CircleX },
  },
  meeting: {
    Confirmed: { tone: "positive", emphasis: "soft", icon: CalendarCheck },
    Cancelled: { tone: "danger", emphasis: "soft", icon: CalendarX },
    Completed: { tone: "neutral", emphasis: "solid", icon: CircleCheck },
  },
  cv: {
    Uploaded: { tone: "neutral", emphasis: "outline", icon: FileUp },
    Parsing: { tone: "neutral", emphasis: "dashed", icon: LoaderCircle },
    Parsed: { tone: "accent", emphasis: "outline", icon: FileSearch },
    Confirmed: { tone: "positive", emphasis: "soft", icon: FileCheck },
    Failed: { tone: "danger", emphasis: "soft", icon: FileX },
  },
  band: {
    Recommended: { tone: "positive", emphasis: "soft", icon: Sparkles },
    Possible_Fit: { tone: "neutral", emphasis: "soft", icon: Target },
    Stretch: { tone: "neutral", emphasis: "outline", icon: TrendingUp },
  },
  referral: {
    Requested: { tone: "neutral", emphasis: "soft", icon: Hourglass },
    Sent_To_Referrer: { tone: "accent", emphasis: "soft", icon: Send },
    Referred: { tone: "positive", emphasis: "solid", icon: BadgeCheck },
    Declined: { tone: "danger", emphasis: "soft", icon: CircleX },
  },
};

/** The i18n prefix of each kind's labels; the value is appended. */
export const STATUS_LABEL_PREFIX: Record<StatusKind, string> = {
  lifecycle: "candidate.states",
  job: "jobs.status",
  application: "applications.status",
  referrer: "referrer.state",
  meeting: "scheduling.meetingStatus",
  cv: "cv.status",
  band: "matching.bands",
  referral: "referrals.status",
};

export function statusLabelKey<K extends StatusKind>(
  kind: K,
  value: StatusValues[K],
): string {
  return `${STATUS_LABEL_PREFIX[kind]}.${value}`;
}

const CLASSES: Record<Tone, Record<Emphasis, string>> = {
  neutral: {
    solid: "bg-primary text-primary-foreground",
    soft: "bg-muted text-foreground",
    outline: "border-input bg-card text-foreground",
    dashed: "border-dashed border-input text-muted-foreground",
  },
  accent: {
    solid: "bg-brand text-brand-foreground",
    soft: "bg-brand-soft text-brand-soft-foreground",
    outline: "border-brand bg-card text-brand-soft-foreground",
    dashed: "border-dashed border-brand text-brand-soft-foreground",
  },
  positive: {
    solid: "bg-positive text-positive-foreground",
    soft: "bg-positive-soft text-positive-soft-foreground",
    outline: "border-positive bg-card text-positive-soft-foreground",
    dashed: "border-dashed border-positive text-positive-soft-foreground",
  },
  danger: {
    solid: "bg-destructive text-white",
    soft: "bg-destructive/10 text-destructive",
    outline: "border-destructive bg-card text-destructive",
    dashed: "border-dashed border-destructive text-destructive",
  },
};

export function statusClasses(style: StatusStyle): string {
  return CLASSES[style.tone][style.emphasis];
}
