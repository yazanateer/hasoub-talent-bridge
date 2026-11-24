import { z } from "zod";

/**
 * Mirror of identity-service `check_password_policy` (gap G5): not blank, at
 * least `AUTH_PASSWORD_MIN_LENGTH` (default 12), at most 1024 characters. The
 * server's 422 stays authoritative.
 */
export const PASSWORD_MIN_LENGTH = 12;
export const PASSWORD_MAX_LENGTH = 1024;
export const EMAIL_MAX_LENGTH = 254;

export type PasswordRule = "required" | "minLength" | "maxLength";

/** Every rule the password breaks, in a stable order. */
export function unmetRules(password: string): PasswordRule[] {
  const rules: PasswordRule[] = [];
  if (password.trim().length === 0) rules.push("required");
  if (password.length < PASSWORD_MIN_LENGTH) rules.push("minLength");
  if (password.length > PASSWORD_MAX_LENGTH) rules.push("maxLength");
  return rules;
}

/** i18n key of a rule message (interpolate `min` / `max`). */
export function ruleKey(rule: PasswordRule): string {
  return `auth.password.rules.${rule}`;
}

/** Email: required, syntax, at most 254 characters (requirements 1.4, 3.3). */
export const emailSchema = z
  .string()
  .trim()
  .min(1, "auth.errors.emailRequired")
  .max(EMAIL_MAX_LENGTH, "auth.errors.emailTooLong")
  .pipe(z.email("auth.errors.emailInvalid"));

/** Password: every unmet rule is reported in one message list. */
export const passwordSchema = z.string().superRefine((value, ctx) => {
  for (const rule of unmetRules(value)) {
    ctx.addIssue({ code: "custom", message: ruleKey(rule) });
  }
});
