import { StatusBadge } from "@/components/patterns/StatusBadge";
import type { JobStatus } from "@/lib/jobs/jobsApi";

export function JobStatusBadge({ status }: { status: JobStatus }) {
  return <StatusBadge kind="job" value={status} testId="job-status" />;
}
