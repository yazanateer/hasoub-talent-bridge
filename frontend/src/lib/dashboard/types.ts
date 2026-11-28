/**
 * TypeScript mirrors of the dashboard response schemas
 * (admin-dashboard-and-analytics design, "Data Models"). Names, states, dates
 * and counts only: no contact detail, note or write-up.
 */
import type { ApplicationStatus } from "@/lib/applications/schemas";
import type { LifecycleState } from "@/lib/candidates/candidatesApi";
import type { JobSource, JobStatus } from "@/lib/jobs/jobsApi";

// candidate-service
export interface QueueCandidate {
  record_id: string;
  full_name: string;
  waiting_since: string;
}

export interface InactiveCandidate {
  record_id: string;
  full_name: string;
  last_activity_at: string | null;
  days: number;
}

export type MeetingKind = "video" | "phone" | "in_person";

export interface TodayMeeting {
  meeting_id: string;
  record_id: string;
  candidate_name: string;
  start: string;
  duration_minutes: number;
  format: MeetingKind;
  owner_admin_account_id: string;
}

export interface PipelineItem {
  record_id: string;
  full_name: string;
  lifecycle_state: LifecycleState;
  entered_state_at: string;
  last_activity_at: string | null;
  activity_partial: boolean;
}

export interface PipelinePage {
  items: PipelineItem[];
  next_cursor: string | null;
}

export interface PipelineCounts {
  counts: Partial<Record<LifecycleState, number>>;
}

export interface Period {
  start: string;
  end: string;
}

export interface MonthCount {
  month: string;
  placed: number;
}

export interface CandidateAnalytics {
  period: Period;
  by_state: Record<LifecycleState, number>;
  placed_per_month: MonthCount[];
  median_days_to_placed: number | null;
  placements_in_period: number;
}

// job-service
export type JobAttentionRule = "job_no_interest" | "job_expiring";
export type JobsSort = "expiry" | "interested" | "submitted";

export interface JobAttentionItem {
  job_id: string;
  title: string;
  company_name: string;
  rule: JobAttentionRule;
  days: number;
}

export interface JobsOverviewRow {
  job_id: string;
  title: string;
  company_name: string;
  source: JobSource;
  status: JobStatus;
  expired: boolean;
  posted_by_name: string | null;
  expiry_date: string;
  interested: number | null;
  submitted: number | null;
}

export interface JobsOverview {
  rows: JobsOverviewRow[];
  counts_available: boolean;
}

export interface ReferralJobRank {
  job_id: string;
  title: string;
  company_name: string;
  submitted: number;
}

// application-service
export interface ApplicationAttentionItem {
  application_id: string;
  job_id: string;
  candidate_account_id: string;
  job_title: string | null;
  candidate_name: string | null;
  status: ApplicationStatus;
  days: number;
}

export interface ApplicationStatusCounts {
  active: Partial<Record<ApplicationStatus, number>>;
  closed: Partial<Record<ApplicationStatus, number>>;
  stale: number;
}

/** The rules of the Needs_Attention list (requirement 2.6). */
type CandidateRule = "application_stalled" | "candidate_inactive";
export type AttentionRule = CandidateRule | JobAttentionRule;
