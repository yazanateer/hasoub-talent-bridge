// Feature: ui-integration-and-demo-readiness, Property 6: Credential form validation
import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { z } from "zod";

import {
  EMAIL_MAX_LENGTH,
  emailSchema,
  PASSWORD_MAX_LENGTH,
  PASSWORD_MIN_LENGTH,
  passwordSchema,
  unmetRules,
} from "@/lib/auth/passwordPolicy";

describe("Property 6: credential form validation (1.4, 1.5, 3.3, 3.7)", () => {
  it("accepts a password iff it breaks no rule, listing exactly the broken ones", () => {
    fc.assert(
      fc.property(
        fc.oneof(
          fc.string({ maxLength: 40 }),
          fc.string({ minLength: 1000, maxLength: 1100 }),
          fc.constantFrom(" ".repeat(12), "\t".repeat(20)),
        ),
        (password) => {
          const expected = [
            ...(password.trim().length === 0 ? ["required"] : []),
            ...(password.length < PASSWORD_MIN_LENGTH ? ["minLength"] : []),
            ...(password.length > PASSWORD_MAX_LENGTH ? ["maxLength"] : []),
          ];
          expect(unmetRules(password)).toEqual(expected);
          expect(passwordSchema.safeParse(password).success).toBe(
            expected.length === 0,
          );
        },
      ),
      { numRuns: 300 },
    );
  });

  it("accepts an email iff it has valid syntax and at most 254 characters", () => {
    fc.assert(
      fc.property(
        fc.oneof(fc.emailAddress(), fc.string({ maxLength: 300 })),
        (email) => {
          const trimmed = email.trim();
          const valid =
            trimmed.length > 0 &&
            trimmed.length <= EMAIL_MAX_LENGTH &&
            z.email().safeParse(trimmed).success;
          expect(emailSchema.safeParse(email).success).toBe(valid);
        },
      ),
      { numRuns: 300 },
    );
  });
});
