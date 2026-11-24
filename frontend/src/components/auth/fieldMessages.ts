import type { FieldError } from "react-hook-form";

/** Every message of a field error, including all criteria (`criteriaMode: "all"`). */
export function fieldMessages(error: FieldError | undefined): string[] {
  if (!error) return [];
  const messages = new Set<string>();
  for (const value of Object.values(error.types ?? {})) {
    for (const message of Array.isArray(value) ? value : [value]) {
      if (typeof message === "string") messages.add(message);
    }
  }
  if (messages.size === 0 && error.message) messages.add(error.message);
  return [...messages];
}
