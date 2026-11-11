import { z } from "zod";

import { toUtcIso } from "@/lib/scheduling/time";

// Messages are i18n keys; components render them with t().
const MIN_PROPOSAL_SLOTS = 2;
const MIN_COUNTER_SLOTS = 1;
const MAX_SLOTS = 5;

const slotSchema = z.object({
  /** A `datetime-local` value in the viewer's time zone. */
  start: z
    .string()
    .refine((value) => toUtcIso(value) !== null, "scheduling.errors.start"),
  duration_minutes: z
    .number("scheduling.errors.duration")
    .int("scheduling.errors.duration")
    .min(15, "scheduling.errors.duration")
    .max(120, "scheduling.errors.duration"),
});

export type SlotFormValue = z.infer<typeof slotSchema>;

const PHONE_RE = /^\+?\d+$/;

function validDetail(kind: string, detail: string): boolean {
  if (kind === "video") {
    if (detail.length < 1 || detail.length > 2048 || /\s/.test(detail)) {
      return false;
    }
    try {
      const url = new URL(detail);
      return url.protocol === "https:" && url.hostname.length > 0;
    } catch {
      return false;
    }
  }
  if (kind === "phone") {
    return detail.length >= 7 && detail.length <= 20 && PHONE_RE.test(detail);
  }
  const address = detail.trim();
  return address.length >= 1 && address.length <= 300;
}

const formatSchema = z
  .object({
    kind: z.enum(["video", "phone", "in_person"]),
    detail: z.string(),
  })
  .refine((value) => validDetail(value.kind, value.detail), {
    message: "scheduling.errors.detail",
    path: ["detail"],
  });

/** A Slot_Proposal: 2 to 5 slots, checked before any request is sent (14.8). */
export const proposalSchema = z.object({
  slots: z
    .array(slotSchema)
    .min(MIN_PROPOSAL_SLOTS, "scheduling.errors.proposalCount")
    .max(MAX_SLOTS, "scheduling.errors.proposalCount"),
  format: formatSchema,
});

export type ProposalFormValue = z.infer<typeof proposalSchema>;

/** A Counter_Proposal: 1 to 5 slots (14.8). */
export const counterSchema = z.object({
  slots: z
    .array(slotSchema)
    .min(MIN_COUNTER_SLOTS, "scheduling.errors.counterCount")
    .max(MAX_SLOTS, "scheduling.errors.counterCount"),
});

export type CounterFormValue = z.infer<typeof counterSchema>;

export const reasonSchema = z.object({
  reason: z.string().trim().max(500, "scheduling.errors.reason"),
});

export type ReasonFormValue = z.infer<typeof reasonSchema>;

export const outcomeSchema = z
  .object({
    decision: z.enum(["approve", "decline"]),
    write_up: z
      .string()
      .trim()
      .min(1, "scheduling.errors.writeUp")
      .max(10_000, "scheduling.errors.writeUp"),
    decline_message: z
      .string()
      .trim()
      .max(2000, "scheduling.errors.declineMessage"),
  })
  .refine(
    (value) => value.decision !== "decline" || value.decline_message.length > 0,
    { message: "scheduling.errors.declineMessage", path: ["decline_message"] },
  );

export type OutcomeFormValue = z.infer<typeof outcomeSchema>;

/** Form slots to the API's UTC instants; call only after the schema passed. */
export function toSlotInputs(
  slots: SlotFormValue[],
): { start: string; duration_minutes: number }[] {
  return slots.map((slot) => ({
    start: toUtcIso(slot.start) ?? "",
    duration_minutes: slot.duration_minutes,
  }));
}

/** A blank slot for a newly added form row. */
export function emptySlot(): SlotFormValue {
  return { start: "", duration_minutes: 30 };
}
