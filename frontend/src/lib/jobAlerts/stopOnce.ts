import { type StopResult, stopJobAlerts } from "@/lib/jobAlerts/jobAlertsApi";

/**
 * One stop request per token per page load, even when React StrictMode runs an
 * effect twice (job-alerts 4.2). Retry clears the entry.
 */
const requests = new Map<string, Promise<StopResult>>();

export function stopOnce(token: string): Promise<StopResult> {
  let request = requests.get(token);
  if (!request) {
    request = stopJobAlerts(token);
    requests.set(token, request);
  }
  return request;
}

export function forgetStop(token: string): void {
  requests.delete(token);
}
