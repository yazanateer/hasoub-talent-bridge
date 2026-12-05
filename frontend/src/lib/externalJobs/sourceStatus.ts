import type { ExternalSource } from "@/lib/externalJobs/externalJobsApi";

export type SourceStatus = "enabled" | "disabled" | "awaiting_approval";

/** A Source that was never approved waits for approval; otherwise its Enabled state. */
export function sourceStatus(source: ExternalSource): SourceStatus {
  if (source.enabled) return "enabled";
  return source.latest_approval ? "disabled" : "awaiting_approval";
}
