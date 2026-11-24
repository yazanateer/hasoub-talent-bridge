import { type Account, verifyEmail } from "@/lib/auth/authApi";

/**
 * One verification request per token per page load, even when React
 * StrictMode runs an effect twice (requirement 2.1). Retry clears the entry.
 */
const requests = new Map<string, Promise<Account>>();

export function verifyOnce(token: string): Promise<Account> {
  let request = requests.get(token);
  if (!request) {
    request = verifyEmail(token);
    requests.set(token, request);
  }
  return request;
}

export function forgetVerification(token: string): void {
  requests.delete(token);
}
