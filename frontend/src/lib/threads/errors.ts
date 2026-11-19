import { isAxiosError } from "axios";

import { errorBody } from "@/lib/candidates/candidatesApi";

/**
 * What a failed thread request means for the screen (threads 21.7, 22.9, 24.5,
 * 24.6, 24.12). 401 and the generic 403 are also handled globally by the API
 * interceptor (sign-in redirect, not-authorized view); a Referrer's
 * ``referrer_not_approved`` 403 stays on the page (23.8).
 */
export type ThreadErrorKind =
  | "unauthenticated"
  | "forbidden"
  | "notApproved"
  | "notFound"
  | "validation"
  | "temporary"
  | "generic";

export function threadErrorKind(error: unknown): ThreadErrorKind {
  if (!isAxiosError(error) || error.response === undefined) return "temporary";
  const status = error.response.status;
  if (status === 401) return "unauthenticated";
  if (status === 403) {
    return errorBody(error)?.code === "referrer_not_approved"
      ? "notApproved"
      : "forbidden";
  }
  if (status === 404) return "notFound";
  if (status === 422) return "validation";
  if (status >= 500) return "temporary";
  return "generic";
}

const KEYS: Record<ThreadErrorKind, string> = {
  unauthenticated: "threads.errors.forbidden",
  forbidden: "threads.errors.forbidden",
  notApproved: "threads.referrer.notApproved",
  notFound: "threads.errors.notFound",
  validation: "threads.errors.validation",
  temporary: "threads.errors.temporary",
  generic: "threads.errors.generic",
};

/** The i18n key describing a failed thread request. */
export function threadErrorKey(error: unknown): string {
  return KEYS[threadErrorKind(error)];
}

/** Whether polling must stop for good after this failure (24.5, 24.6). */
export function stopsPolling(error: unknown): boolean {
  const kind = threadErrorKind(error);
  return (
    kind === "unauthenticated" || kind === "forbidden" || kind === "notFound"
  );
}
