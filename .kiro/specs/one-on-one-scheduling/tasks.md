# Implementation Plan

**Status:** approved (2026-11-08)

## Overview

This plan implements the HasoubLabs one-on-one scheduling flow entirely inside
**`candidate-service`**, following the design in `design.md`. It adds no
microservice, provisions no AWS resource and runs fully on the local stack
(Postgres, `LocalEmailSink`, a local interval reminder trigger).

Implementation language is **Python 3.12 (uv)** for the backend and
**TypeScript (React, Vite)** for the Frontend, as in `.kiro/steering/tech.md`
and the design. The plan proceeds in this order, each task building on earlier
ones and ending wired into an importable surface:

1. Additive `shared.email` extensions: message attachments and the scheduling
   Templates (EN/AR/HE).
2. Additive `identity-service` internal contact endpoint
   (`GET /internal/accounts/{id}/contact`).
3. `candidate-service` foundations: settings and `.env.example`, the new
   cause-gated lifecycle edge, enums and error types.
4. Data model and Alembic revision `0005_one_on_one_scheduling`.
5. Pure rule modules (slots, scheduling state machine, reminder rules, `.ics`
   printer/parser and builder), which carry most property tests.
6. Typed identity contact client, notification intents, and the
   `SchedulingNotifier` on top of the shared `Email_Capability`.
7. Reminder store, dispatcher and replaceable trigger.
8. Service layer (`SchedulingService`, `OutcomeService`), including the
   uncommitted approve/decline split, the review-queue fix and the decline
   withdrawal hook.
9. Pydantic schemas (separate Candidate/HL_Admin shapes), routers and app
   wiring.
10. Integration tests, then the Frontend (EN/AR/HE with RTL), then docs.

Dependencies: the only new dependency is `icalendar`, added to the **dev group
of `candidate-service` only** as an independent iCalendar validity oracle for
Property 14 (the design names it; confirm its licence when the lock file is
updated, and add no AGPL package). Hypothesis is already a dev dependency of
`candidate-service` and `shared`. The Frontend adds no dependency.

Testing conventions:

- Property-based tests use Hypothesis with `@settings(max_examples=100)` (or a
  profile with a floor of 100), one test per design property, tagged
  `# Feature: one-on-one-scheduling, Property {n}: {title}`.
- Pure properties (1 to 8, 10 to 16, 17 to 20 predicates, and the pure binding
  of 9, 11, 12) run with **no `DATABASE_URL`**. Persistence-spanning,
  concurrency and end-to-end tests are marked `integration` and skipped when
  `DATABASE_URL` is unset, following each service's `requires_db` pattern.
- To let property sub-tasks run in the same wave without editing one file, the
  design's single test files are split into one file per property group (for
  example `tests/services/test_slots_validation.py`). The mirror of `app/`
  layout is kept.
- No test contacts AWS, sends real email or reads another service's database.

Task completion criteria:

- **Backend task** - complete only when, run from every affected service
  directory (`backend/services/candidate-service/`,
  `backend/services/identity-service/` and/or `backend/shared/`), all of
  `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .` and
  `uv run pytest` pass with no AWS environment present.
- **Frontend task** - complete only when, from `frontend/`,
  `npm run lint && npm run format:check && npm run typecheck && npm run test && npm run build`
  pass.
- **Cross-service tasks** (2.x, 10.1, 10.2) also pass the contract test between
  the `identity-service` contact endpoint and the `candidate-service` client.
- Every new Alembic revision is generated with autogenerate, reviewed by hand,
  and verified with `uv run alembic upgrade head`.

## Tasks

- [x] 1. Extend the shared Email_Capability with attachments and scheduling Templates
  - [x] 1.1 Add the `Attachment` value object and attachment validation
    - In `backend/shared/shared/email/messages.py` add a frozen `Attachment`
      dataclass (`filename`, `media_type`, `content: bytes`, `parameters:
      Mapping[str, str]` defaulting to empty) and an `attachments:
      tuple[Attachment, ...] = ()` field on both `PreparedMessage` and
      `RenderedMessage`; the empty default keeps every existing caller and test
      unchanged
    - Create `backend/shared/shared/email/attachments.py` with
      `ALLOWED_ATTACHMENT_MEDIA_TYPES = frozenset({"text/calendar"})`,
      `MAX_ATTACHMENTS = 3`, `MAX_ATTACHMENT_BYTES = 262_144` and
      `validate_attachments(attachments) -> list[str]` rejecting a disallowed
      media type, an unsafe filename (not a basename, over 100 characters, path
      separators or control characters), too many attachments and oversize
      content
    - Add no domain logic and no import of any owning-service module
    - _Requirements: 7.7_
  - [x] 1.2 Wire attachments through the engine, renderer helper and local sink
    - In `engine.py` call `validate_attachments` next to the template check in
      `DeliveryEngine.submit` and raise `EmailValidationError(["attachments"])`
      **before any Send_Attempt**; leave `EmailSender.send`, `Delivery_State`,
      `store.py` and `models.py` unchanged (Delivery_Records still hold no
      message content or attachment data)
    - In `templates.py` pass `attachments` through `TemplateRenderer.render`
      unchanged and add `render_text(template_id, locale, data) ->
      RenderedText(subject, body, locale, direction)` that performs the same
      substitution and locale fallback without needing a recipient (used for the
      calendar title and description)
    - In `senders/local.py` make `LocalEmailSink` record the whole
      `RenderedMessage` including attachments (media type, parameters such as
      `method`, full bytes) in `RecordedEmail`; in `smtp` mode add each
      attachment with `EmailMessage.add_attachment(content, maintype, subtype,
      filename=..., params=...)`; in `console` mode log filename, media type and
      method only, never the bytes
    - Document in `senders/ses.py` (not implemented) that a future SES sender
      must map attachments to a raw MIME send or return `TERMINAL_FAILURE` and
      must never drop one silently; extend the parametrized `EmailSender`
      conformance suite with an attachment case
    - _Requirements: 7.7, 7.8, 9.1_
  - [x] 1.3 Add the scheduling Templates in English, Arabic and Hebrew
    - Create `en.txt`, `ar.txt` and `he.txt` under
      `backend/shared/shared/email/templates/<id>/` for `slot_proposed`,
      `counter_proposed`, `counter_accepted`, `counter_rejected`,
      `meeting_confirmed`, `reschedule_requested`, `meeting_rescheduled`,
      `meeting_cancelled`, `meeting_reminder`, `calendar_event` and
      `calendar_event_cancelled`, each a `string.Template` subject and body
      carrying only localized display strings and the placeholders from the
      design's "Template data conventions" (slot list, UTC ISO times, ISO 8601
      durations, `format_details`, `reason` with `-` when absent, `counterparty`,
      `link`)
    - Register the ids in `TEMPLATE_IDS` in `templates.py` (the registry already
      refuses a template missing any locale); no user-facing string is added in
      code; no Template references an Outcome_Write_Up or other Internal_Content
    - _Requirements: 1.12, 8.9, 9.3, 9.4, 9.5, 7.4, 7.5, 9.12_
  - [ ]* 1.4 Write property test for attachment passthrough in the Email_Capability
    - Add `backend/shared/tests/email/test_attachments.py`
    - **Property 17: Attachment passthrough in the Email_Capability**
    - Valid sets (media type `text/calendar`, arbitrary bytes up to the cap, any
      `method` parameter) submitted through `DeliveryEngine` to `LocalEmailSink`
      are recorded with equal bytes, media type and parameters; invalid sets
      raise a validation error before any Send_Attempt; the conformance suite
      shows an attachment is delivered or reported as a failure, never dropped
    - **Validates: Requirements 7.7, 7.8**
    - _Requirements: 7.7, 7.8_

- [x] 2. Add the additive identity-service internal contact endpoint
  - [x] 2.1 Implement `GET /internal/accounts/{account_id}/contact`
    - In `backend/services/identity-service/app/core/config.py` add
      `IDENTITY_INTERNAL_API_KEY` (local placeholder default
      `local-dev-identity-internal-key`); when `APP_ENV != "dev"` and the key is
      still the placeholder, startup fails naming the setting; document it in
      identity's `.env.example`
    - Add `AccountContactRead(email, preferred_locale)` to
      `app/schemas/auth.py` and `AccountService.get_contact(account_id)` (no
      actor, returns only those two fields, only for `Active` accounts)
    - Create `app/api/internal_accounts.py` registered at `/internal` in
      `app/api/router.py`: compare `X-Internal-Api-Key` with
      `hmac.compare_digest`; 401 on a missing or wrong key; 404 for an unknown
      or non-`Active` account; 200 `{email, preferred_locale}` otherwise; no
      role, state or password data is returned
    - _Requirements: 9.7, 9.8, 15.4, 15.8_
  - [ ]* 2.2 Write endpoint and startup tests for the contact endpoint
    - In identity's `tests/api/test_internal_accounts.py`: 401 without and with
      a wrong key, 404 for unknown and non-`Active` accounts, exact response
      shape `{email, preferred_locale}`; startup fails with the placeholder key
      when `APP_ENV != "dev"` and the error names `IDENTITY_INTERNAL_API_KEY`
    - _Requirements: 9.7, 15.8_

- [x] 3. Candidate-service foundations: settings, lifecycle edge, enums and errors
  - [x] 3.1 Add the new settings and document them in `.env.example`
    - In `backend/services/candidate-service/app/core/config.py` add
      `REMINDER_LEAD_TIME_MINUTES` (default `1440`, read as text, lenient: absent,
      non-numeric, zero, negative or outside 1 to 43200 falls back to 1440),
      `REMINDER_TRIGGER` (`local` | `disabled`, default `local`),
      `REMINDER_POLL_INTERVAL_SECONDS` (integer 1 to 120, default `30`),
      `REMINDER_BATCH_SIZE` (integer 1 to 500, default `50`),
      `SCHEDULING_ORGANIZER_EMAIL` (syntactic email, default
      `no-reply@hasoub.local`) and `IDENTITY_INTERNAL_API_KEY` (placeholder
      default; non-`dev` `APP_ENV` with the placeholder fails startup); every
      invalid value except the lead time refuses startup with an error naming
      the setting
    - Document every new key with its local default in the service's
      `.env.example`; add no AWS key; with none of the new keys set the service
      starts on the documented defaults
    - Add `icalendar` to the **dev** dependency group in `pyproject.toml` and
      run `uv sync`
    - _Requirements: 8.2, 8.8, 15.2, 15.3, 15.8, 9.11_
  - [x] 3.2 Add the cause-gated `One_on_One_Scheduled -> Under_Review` edge
    - In `app/services/lifecycle.py` add `(ONE_ON_ONE_SCHEDULED, UNDER_REVIEW)` to
      `PERMITTED`, add `TransitionCause` (`MEETING_CANCELLED`) and a
      `CAUSE_REQUIRED` data table, and change `transition(frm, to, *, cause=None)`
      so an edge in `CAUSE_REQUIRED` raises `TransitionNotPermitted` unless the
      cause is in its set; leave `TERMINAL` and `ADMIN_ONLY_TARGETS` unchanged
    - Update the spec-2 test asserting "exactly six permitted transitions" to
      seven, keeping every other permitted transition, terminal state and
      explicit-admin rule asserted unchanged
    - _Requirements: 11.2, 11.3, 11.5, 11.6_
  - [ ]* 3.3 Write property test for the lifecycle transition table
    - In `tests/services/test_lifecycle.py` (extended)
    - **Property 10: Lifecycle transition table and the cancel-only edge**
    - **Validates: Requirements 11.2, 11.3, 11.5, 11.6**
    - _Requirements: 11.2, 11.3, 11.5, 11.6_
  - [x] 3.4 Add enums, error types and schema extensions
    - In `app/models/enums.py` add `SchedulingRequestStatus`, `MeetingStatus`,
      `MeetingFormat`, `SlotOrigin`, `OutcomeDecision`, `ReminderParty`,
      `ReminderStatus`, and extend `TimelineEventType` with `slot_proposed`,
      `proposal_withdrawn`, `slot_accepted`, `counter_proposed`,
      `counter_accepted`, `counter_rejected`, `reschedule_requested`,
      `meeting_rescheduled`, `meeting_cancelled`, `meeting_outcome_recorded`
      (keep `SCHEDULED_ONE_ON_ONE` defined but unused by this feature)
    - In `app/services/errors.py` add `SchedulingConflict(Conflict)` with codes
      `scheduling_request_exists`, `scheduling_request_status_conflict`,
      `counter_proposal_exists`, `slot_unavailable`, `meeting_not_started`,
      `meeting_not_cancellable`, `meeting_not_reschedulable`, `outcome_exists`,
      and `SlotNotInProposal(ValidationFailed)`; add `SYSTEM_ACTOR_ID =
      "system:scheduling"` (reserved, per the design)
    - Add `current_status: str | None` to `ErrorBody` in `app/schemas/errors.py`
      and set it from the error handler in `app/api/errors.py`; add `detail:
      dict | None` to `TimelineEntryAdmin` in `app/schemas/timeline.py` and leave
      `TimelineEntrySelf` without `detail` or actor fields
    - Error messages are fixed strings and contain no internal address
    - _Requirements: 1.5, 1.6, 1.7, 3.2, 3.3, 3.4, 4.3, 4.5, 12.8, 12.10, 15.5_

- [x] 4. Checkpoint - shared, identity and candidate foundations green
  - Ensure all tests pass in `backend/shared`, `identity-service` and
    `candidate-service` (ruff check, ruff format --check, mypy, pytest) with no
    AWS environment present, ask the user if questions arise.

- [x] 5. Data model and migration
  - [x] 5.1 Add the scheduling ORM models
    - Create models in `app/models/` (one file per aggregate:
      `scheduling_request.py` with `SchedulingRequest` and `SchedulingSlot`,
      `meeting.py` with `Meeting`, `MeetingOutcome` and
      `MeetingRescheduleRequest`, `meeting_reminder.py`) exactly as in the
      design's table: `scheduling_request` with a **partial unique index on
      `(record_id) WHERE status IN ('Proposed','Countered')`**; `scheduling_slot`
      with `CHECK duration_minutes BETWEEN 15 AND 120` and
      `unique(request_id, origin, start_utc)`; `meeting` with a **partial unique
      index on `(record_id) WHERE status = 'Confirmed'`**, `ix(status,
      start_utc)` and the duration check; `meeting_outcome` as a **separate
      table** with a unique `meeting_id` and `CHECK char_length(btrim(write_up))
      BETWEEN 1 AND 10000`; `meeting_reschedule_request`; `meeting_reminder` with
      `unique(meeting_id, start_utc, party)` and `ix(status, due_at)`; use
      `use_alter` for the mutual `meeting`/`scheduling_request` foreign keys
    - Register the models for Alembic and ensure the existing immutability
      listeners still guard scheduling timeline entries
    - _Requirements: 3.6, 10.4, 12.5, 13.8, 15.1, 15.4_
  - [x] 5.2 Generate and review Alembic revision `0005_one_on_one_scheduling`
    - Set `down_revision = "0004_email_delivery"`; autogenerate, then review by
      hand; run `ALTER TYPE candidate_timeline_event_type ADD VALUE IF NOT
      EXISTS ...` for each new event type inside
      `op.get_context().autocommit_block()`; provide a working downgrade for the
      tables (enum values are documented as not removable); verify `uv run
      alembic upgrade head`
    - _Requirements: 12.1, 15.1_
  - [ ]* 5.3 Write migration upgrade/downgrade test
    - Extend `tests/alembic/test_migrations.py`: upgrade to head creates the six
      tables, indexes and checks (including both partial unique indexes and the
      new enum values); downgrade removes the tables; marked `integration`,
      skipped when `DATABASE_URL` is unset
    - _Requirements: 3.6, 12.1_

- [x] 6. Pure slot, format and free-text validation
  - [x] 6.1 Implement `app/services/slots.py`
    - `SlotValue`, `FieldProblem(path, code)`, `normalize_start` (naive ->
      `ValueError`; any offset -> same instant in UTC, seconds and microseconds
      dropped), `validate_slot_set(slots, now, min_count, max_count=5)` reporting
      a path such as `slots`, `slots[2].start`, `slots[1].duration_minutes` for
      **every** offending field (count, 60-minute lead, 15 to 120 minute
      duration, duplicate start, half-open overlap), `is_selectable` (start at
      least `now` + 1 hour), `validate_format` (`video`: `https` URL 1 to 2048
      characters; `phone`: 7 to 20 characters, digits with an optional leading
      `+`; `in_person`: trimmed 1 to 300), `normalize_reason(raw, max_len=500)`
      (trim; `None` when absent; `ValidationFailed(field="reason")` when over
      the limit) and outcome input validators (write-up trimmed 1 to 10000,
      decision in `approve`/`decline`, decline message trimmed 1 to 2000 required
      for `decline`) returning every offending field
    - No FastAPI or SQLAlchemy imports
    - _Requirements: 1.2, 1.3, 1.4, 1.5, 3.1, 3.3, 4.1, 4.4, 4.8, 5.3, 6.1, 6.8, 10.1, 10.7_
  - [ ]* 6.2 Write property test for slot-set validation
    - In `tests/services/test_slots_validation.py`
    - **Property 1: Slot-set validation**
    - **Validates: Requirements 1.2, 1.3, 1.5, 4.1, 4.4**
    - _Requirements: 1.2, 1.3, 1.5, 4.1, 4.4_
  - [ ]* 6.3 Write property test for UTC normalization
    - In `tests/services/test_slots_normalize.py`
    - **Property 2: Slot instants are normalized to UTC**
    - **Validates: Requirements 2.2, 14.5**
    - _Requirements: 2.2, 14.5_
  - [ ]* 6.4 Write property test for the selectability boundary
    - In `tests/services/test_slots_selectable.py`
    - **Property 3: Slot selectability boundary**
    - **Validates: Requirements 3.1, 3.3, 4.6, 4.8**
    - _Requirements: 3.1, 3.3, 4.6, 4.8_
  - [ ]* 6.5 Write property test for Meeting_Format validation
    - In `tests/services/test_slots_format.py`
    - **Property 4: Meeting_Format validation**
    - **Validates: Requirements 1.4, 1.5**
    - _Requirements: 1.4, 1.5_
  - [ ]* 6.6 Write property test for bounded free-text validation
    - In `tests/services/test_slots_text.py`
    - **Property 5: Bounded free-text validation**
    - **Validates: Requirements 5.3, 6.1, 6.8, 10.1, 10.7**
    - _Requirements: 5.3, 6.1, 6.8, 10.1, 10.7_

- [x] 7. Pure scheduling state machine and reminder rules
  - [x] 7.1 Implement `app/services/scheduling_rules.py`
    - `REQUEST_TRANSITIONS`, `MEETING_TRANSITIONS`, `OPEN_STATUSES`, the
      `RecordView`/`RequestView`/`SlotView`/`MeetingView` immutable views, the
      `Effects` value objects (new request status, meeting create/update, lifecycle
      target and cause, timeline event type and allow-listed detail
      `{scheduling_request_id, meeting_id, slot_start}`, reminders to cancel and
      plan, notification kinds) and the pure `decide_propose` (fresh vs
      reschedule mode derived from state), `decide_withdraw`, `decide_select`,
      `decide_counter`, `decide_counter_accept`, `decide_counter_reject`,
      `decide_cancel` (including withdrawing an open replacement request),
      `decide_reschedule_request` and `decide_outcome`
    - Fixed guard order: existence -> state/status (409) -> payload validity
      (422) -> time availability (409); a failed guard raises a `ServiceError`
      and mutates nothing; the cancel edge uses `TransitionCause.MEETING_CANCELLED`
    - Also expose pure `pending_outcome_predicate(meeting, now)` and
      `day_window(day, utc_offset_minutes)` (offset range -840 to 840) used by
      the outcome queries
    - _Requirements: 1.1, 1.6, 1.7, 1.9, 1.10, 3.1, 3.2, 3.3, 3.4, 4.2, 4.3, 4.5, 4.6, 4.7, 4.8, 4.9, 5.1, 5.4, 5.6, 5.7, 6.1, 6.2, 6.5, 10.1, 10.5, 10.6, 10.12, 10.13, 10.14, 11.1, 11.4, 11.5, 11.7_
  - [x] 7.2 Implement `app/services/reminder_rules.py`
    - `resolve_reminder_lead(raw)` (default 24 hours on absent, non-numeric,
      non-finite, zero, negative or out-of-range [1 minute, 30 days]),
      `plan_reminders(...)` (two plans with `due_at = start - lead`, none when
      `start - now < lead`), `ReminderPlan`, `ReminderRowView`,
      `DispatchDecision` and `decide_dispatch` (NOT_YET before due; SKIP when the
      meeting is not `Confirmed`, the start moved, the meeting has started, or the
      record is not `One_on_One_Scheduled`; otherwise SEND)
    - _Requirements: 8.1, 8.2, 8.4, 8.5, 8.6, 8.7_
  - [ ]* 7.3 Write property test for reminder lead-time resolution
    - In `tests/services/test_reminder_rules_lead.py`
    - **Property 6: Reminder lead-time resolution**
    - **Validates: Requirements 8.2**
    - _Requirements: 8.2_
  - [ ]* 7.4 Write property test for reminder planning
    - In `tests/services/test_reminder_rules_plan.py`
    - **Property 7: Reminder planning**
    - **Validates: Requirements 8.1, 8.4, 8.6**
    - _Requirements: 8.1, 8.4, 8.6_

- [x] 8. Calendar invitation printer, parser and builder
  - [x] 8.1 Implement `app/services/invitations.py`
    - `CalendarMethod`, frozen `CalendarInvitation` (equality is the "equivalent"
      of Requirement 7.6), `InvitationEnvelope` (organizer, attendee, DTSTAMP;
      not part of equivalence), `meeting_uid(meeting_id)` (stable
      `f"{meeting_id}@hasoub-talent-bridge"`), `render_invitation` and
      `parse_invitation` (`InvalidInvitation` on malformed input) implementing the
      RFC 5545 subset in the design: CRLF, folding at 75 octets on UTF-8
      character boundaries, TEXT escaping of `\`, `;`, `,` and newline, UTC
      `Z` timestamps, `METHOD`, one `VEVENT` with `UID`, `SEQUENCE`, `SUMMARY`,
      `DESCRIPTION`, `LOCATION`, `X-HASOUB-FORMAT`, `ORGANIZER`, a single
      recipient-only `ATTENDEE`, and `STATUS`
    - No runtime dependency on `icalendar`
    - _Requirements: 7.4, 7.6_
  - [x] 8.2 Implement `app/services/invitation_builder.py`
    - Pure mapping from a `MeetingView`, recipient locale and counterparty label
      to a `CalendarInvitation`: sequence from `meeting.ics_sequence`, method from
      the event, title and description rendered with `renderer.render_text`
      (`calendar_event` / `calendar_event_cancelled`) in the recipient's locale;
      accepts no Outcome_Write_Up or other Internal_Content argument
    - _Requirements: 5.5, 6.3, 7.1, 7.2, 7.3, 7.4, 7.5_
  - [ ]* 8.3 Write property test for the calendar invitation round trip
    - In `tests/services/test_invitations_roundtrip.py`
    - **Property 13: Calendar invitation round trip**
    - **Validates: Requirements 7.6**
    - _Requirements: 7.6_
  - [ ]* 8.4 Write property test for invitation well-formedness and sequence progression
    - In `tests/services/test_invitations_wellformed.py`, using `icalendar` as the
      independent validity oracle
    - **Property 14: Calendar invitation well-formedness and sequence progression**
    - **Validates: Requirements 5.5, 6.3, 7.1, 7.2, 7.3, 7.4**
    - _Requirements: 5.5, 6.3, 7.1, 7.2, 7.3, 7.4_

- [x] 9. Checkpoint - pure rule modules green
  - Ensure all tests pass for the data model, migration and pure rule modules,
    ask the user if questions arise.

- [x] 10. Identity contact client and the SchedulingNotifier
  - [x] 10.1 Extend `app/clients/identity.py` with the contact lookup
    - Add `internal_api_key` to `HttpIdentityClient` and `get_contact(account_id)
      -> ResolvedRecipient` calling `GET /internal/accounts/{id}/contact` with
      `X-Internal-Api-Key`; raise `AccountNotFoundError` on 404 and
      `IdentityUnavailableError` on timeout, 5xx, 401 (logged as
      misconfiguration) or an invalid body; add `ServiceRecipientResolver.resolve`
      returning `None` on any failure; error messages are fixed strings and never
      embed the internal URL; leave `IdentityRecipientResolver` untouched
    - _Requirements: 9.7, 9.8, 13.11, 15.4, 15.5_
  - [ ]* 10.2 Write the cross-service contract test for the contact client
    - `HttpIdentityClient.get_contact` against an `httpx` mock transport using the
      identity endpoint's response shape: 200, 401, 404, timeout and invalid body
    - _Requirements: 9.7, 9.8, 13.11_
  - [x] 10.3 Implement notification intents, data factories and the idempotency key
    - In `app/services/scheduling_notifications.py` add `NotificationKind`,
      `NotificationIntent`, `InvitationSpec`, `notification_key(intent)` (`sched:
      {kind}:{entity_id}:{recipient_account_id}:{event_version}`), and
      `NotificationData` factory functions accepting **only** the allow-listed
      scheduling fields (slot list, formatted times, format detail, reason, link,
      counterparty label) and no `MeetingOutcome` argument; follow the "Template
      data conventions" (UTC ISO times, ISO 8601 durations, `-` for an absent
      reason, `HasoubLabs` or the candidate's full name as counterparty)
    - Define the recipient/kind mapping from the design (counter acceptance sends
      `counter_accepted` to the Candidate and `meeting_confirmed` to the admin,
      each with one invitation)
    - _Requirements: 9.2, 9.6, 9.12, 7.5, 1.12, 4.11_
  - [x] 10.4 Implement `EmailSchedulingNotifier`, the logging notifier and the builder
    - In `scheduling_notifications.py` add the `SchedulingNotifier` Protocol,
      `PendingNotifications` (one-shot, never raises), `EmailSchedulingNotifier`
      (per-intent isolation: resolve the recipient with `ServiceRecipientResolver`,
      render the calendar text and `.ics`, build a `PreparedMessage` with a
      `text/calendar` `Attachment` and the idempotency key, submit through the
      shared `DeliveryEngine`; an unresolved recipient is submitted with
      `recipient_email=None` so a terminal `Failed` is recorded with no
      Send_Attempt; catch `EmailCapabilityError`; always still attempt the other
      party), a `LoggingSchedulingNotifier` that logs kind and ids only, and
      `build_scheduling_notifier(settings, engine, resolver)` selected by the
      **same `NOTIFIER` setting** as the decline notifier
    - Never call an email provider directly; add no second email path
    - _Requirements: 7.7, 7.9, 7.10, 9.1, 9.8, 9.9, 9.10, 9.11, 1.13_
  - [ ]* 10.5 Write property test for the notification idempotency key
    - In `tests/services/test_scheduling_notifications_key.py`
    - **Property 15: Notification idempotency key**
    - **Validates: Requirements 9.6**
    - _Requirements: 9.6_
  - [ ]* 10.6 Write property test for template rendering completeness and locale handling
    - In `tests/services/test_scheduling_notifications_render.py`
    - **Property 16: Template rendering completeness and locale handling**
    - **Validates: Requirements 1.12, 8.9, 9.3, 9.4, 9.5**
    - _Requirements: 1.12, 8.9, 9.3, 9.4, 9.5_
  - [ ]* 10.7 Write example tests for notification failure isolation
    - Fake resolver/sender failures: send fails, identity unreachable, no email
      address; assert a failed Delivery_Record, the other party still sent, no
      exception propagates, and the logging notifier needs no provider
    - _Requirements: 7.9, 7.10, 9.8, 9.10, 9.11_

- [x] 11. Reminder store, dispatcher and replaceable trigger
  - [x] 11.1 Implement the ReminderStore and ReminderDispatcher
    - In `app/services/reminders.py` add the `ReminderStore` Protocol with a SQL
      implementation (`claim_due` using `SELECT ... FOR UPDATE SKIP LOCKED` to
      move `Pending` rows to `Dispatching` and return them with a meeting/record
      snapshot, `finish`, `plan`, `cancel_pending`) and an in-memory
      implementation for pure tests, plus session-level `plan` / `cancel_pending`
      helpers the service layer calls inside the action's transaction
    - Add `ReminderDispatcher.dispatch_due` (claim -> `decide_dispatch` -> SKIP
      marks `Skipped`; SEND builds a `meeting_reminder` intent whose idempotency
      version is derived from the meeting id and start instant, sends through the
      `SchedulingNotifier`, then marks `Sent` or `Failed`); per-claim errors are
      caught and logged; a failed send is never retried by the dispatcher; no
      timeline entry is appended for a Reminder
    - _Requirements: 6.4, 8.1, 8.3, 8.4, 8.5, 8.7, 8.10, 12.6_
  - [x] 11.2 Implement the ReminderTrigger interface and `build_reminder_trigger`
    - In `app/services/reminder_trigger.py` add the `ReminderTrigger` Protocol,
      `LocalIntervalTrigger` (ticks immediately at start, then every
      `REMINDER_POLL_INTERVAL_SECONDS`), `ManualTrigger` (test double with
      `fire()`), `DisabledTrigger`, and `build_reminder_trigger(settings)` that
      fails startup naming `REMINDER_TRIGGER` for an unknown value; the trigger
      only calls `tick`, so all decisions stay in the dispatcher; contacts no AWS
      resource
    - _Requirements: 8.7, 8.8, 15.2, 15.7, 15.8_
  - [ ]* 11.3 Write property test for idempotent, state-aware reminder dispatch
    - In `tests/services/test_reminders_property.py`, driving
      `ReminderDispatcher` with the in-memory store, `ManualTrigger`, a fake clock
      and a fake notifier that can fail, including dispatcher restarts and
      downtime gaps
    - **Property 8: Reminder dispatch is idempotent and state-aware**
    - **Validates: Requirements 6.4, 8.3, 8.4, 8.5, 8.7, 8.10**
    - _Requirements: 6.4, 8.3, 8.4, 8.5, 8.7, 8.10_
  - [ ]* 11.4 Write example test for trigger replaceability and settings
    - The same dispatcher scenario under `LocalIntervalTrigger` (short interval)
      and `ManualTrigger` produces identical sends; `REMINDER_*` invalid values
      fail startup naming the key; a failed send leaves the Meeting unchanged and
      is recorded in the Delivery_Record
    - _Requirements: 8.8, 8.10, 15.7, 15.8_

- [x] 12. Service layer: SchedulingService and OutcomeService
  - [x] 12.1 Split approve/decline into uncommitted cores and fix the review queue
    - In `app/services/candidates.py` add optional `cause`, `detail` and
      `event_type` parameters to `_transition`; split `approve` and `decline`
      into `approve_uncommitted` / `decline_uncommitted` (no commit) and keep the
      existing committing wrappers with unchanged behavior
    - Create `app/services/scheduling_data.py` with the pure-DB helper
      `withdraw_open_requests(db, record_id, actor, at)` (sets `Proposed` /
      `Countered` requests to `Withdrawn` and appends one `proposal_withdrawn`
      timeline entry) and call it from `decline_uncommitted` in the same
      transaction (no import cycle with `SchedulingService`)
    - Fix `list_review_queue` to join the latest `Under_Review` entry per record
      (`MAX(created_at)` grouped by record) so a re-entered record appears once
    - _Requirements: 10.2, 10.3, 10.12, 11.8, 11.9_
  - [x] 12.2 Implement `SchedulingService` core, propose, withdraw and reads
    - In `app/services/scheduling.py` add `SchedulingService`, `Result[T]` and the
      shared operation outline (service-layer role check, resolve record id,
      lock the `candidate_record` row `FOR UPDATE`, re-read with
      `populate_existing`, `decide_*`, apply effects, one timeline entry,
      `commit()`, return `Result` with collected intents; any exception before
      commit rolls back everything including the timeline entry; map
      `IntegrityError` from the partial unique indexes to the same conflict)
    - Implement `propose` (fresh and reschedule modes), `withdraw`,
      `current_for_candidate` (open request else most recent; Candidate lookups
      joined to the Candidate's own record so a missing and a foreign target
      produce the identical `Forbidden`; `NotFound` when the Candidate has no
      request) and `history_for_admin` (creation order ascending, empty list when
      none); `propose` plans nothing until confirmation; create `slot_proposed` /
      `proposal_withdrawn` timeline entries and `slot_proposed` intents
    - _Requirements: 1.1, 1.6, 1.7, 1.8, 1.9, 1.10, 1.11, 1.13, 2.1, 2.3, 2.4, 2.6, 2.7, 2.8, 5.1, 11.5, 11.7, 12.1, 12.3, 12.4, 12.9, 13.1, 13.3, 13.4_
  - [x] 12.3 Implement select, counter-propose, accept and reject counter
    - In `scheduling.py` add `select_slot`, `submit_counter`, `accept_counter`
      and `reject_counter` using the confirm effects from the design in one
      transaction: create the Meeting (or update the existing one in place on a
      reschedule: same id and UID, `ics_sequence + 1`, owner = proposer of the
      replacing request), set the request `Confirmed`, set the record to
      `One_on_One_Scheduled` in fresh mode only (no lifecycle fields on a
      reschedule entry), cancel `Pending` reminder rows and plan new ones through
      the 11.1 helpers, append exactly one timeline entry
      (`slot_accepted`, `counter_accepted` or `meeting_rescheduled`), and emit
      `meeting_confirmed` / `meeting_rescheduled` / `counter_*` intents with the
      invitation spec
    - A rejected counter-proposal sets the request `Unresolved`, leaves the
      Lifecycle_State unchanged and keeps an existing Meeting `Confirmed` at its
      original slot
    - _Requirements: 3.1, 3.2, 3.3, 3.4, 3.5, 3.6, 3.7, 3.8, 4.1, 4.2, 4.3, 4.4, 4.5, 4.6, 4.7, 4.8, 4.9, 4.10, 4.11, 5.4, 5.5, 5.7, 8.4, 11.1, 11.4, 12.1, 12.2_
  - [x] 12.4 Implement reschedule request and cancel
    - In `scheduling.py` add `request_reschedule` (record in
      `meeting_reschedule_request` with the optional trimmed reason, keep the
      Meeting `Confirmed`, `reschedule_requested` timeline entry and intent to
      the owning admin; reject a started, `Cancelled` or `Completed` Meeting with
      a conflict) and `cancel` (permitted for any `HL_Admin` and for the linked
      Candidate only; atomically set the Meeting and its request `Cancelled`,
      store reason, actor, role and time, withdraw any open replacement request,
      move the record `One_on_One_Scheduled -> Under_Review` with
      `TransitionCause.MEETING_CANCELLED`, cancel pending reminders, bump
      `ics_sequence`, append `meeting_cancelled` (plus `proposal_withdrawn` when
      applicable), emit `meeting_cancelled` intents with a `CANCEL` invitation to
      both parties and the trimmed reason visible to the other party)
    - _Requirements: 5.2, 5.3, 5.6, 5.8, 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 7.2, 7.3, 12.1, 13.5_
  - [x] 12.5 Implement `OutcomeService`
    - In `app/services/meeting_outcomes.py` add `record` (HL_Admin only, checked
      in the service layer; validate input; require `Confirmed`, started and no
      existing outcome; in one transaction insert `meeting_outcome`, set the
      Meeting `Completed`, call `approve_uncommitted` or `decline_uncommitted`
      with the decline message, cancel pending reminders, append one
      `meeting_outcome_recorded` entry with from/to states and `detail =
      {decision, meeting_id}` and never the write-up; roll back everything if the
      transition fails; after commit a decline sends the existing decline
      notification unchanged), `pending_outcome` and `meetings_on_day` using the
      7.1 predicate and window; nothing here approves or declines automatically,
      and no AI path receives `meeting_outcome`
    - _Requirements: 10.1, 10.2, 10.3, 10.4, 10.5, 10.6, 10.7, 10.8, 10.9, 10.10, 10.11, 10.12, 10.13, 10.14, 12.1, 12.7, 13.9_
  - [ ]* 12.6 Build the pure model interpreter and state machine test support
    - Add `tests/support/scheduling_model.py`: an in-memory interpreter that
      applies the `Effects` values of the 7.1 `decide_*` functions to a model of
      records, requests, meetings and the timeline, plus Hypothesis command
      strategies (propose, withdraw, select, counter, accept/reject counter,
      request reschedule, cancel, record outcome, decline candidate, advance
      clock) usable by a `RuleBasedStateMachine`
    - _Requirements: 3.6, 11.9, 12.3_
  - [ ]* 12.7 Write stateful property test for the request and Meeting state machine
    - In `tests/services/test_scheduling_machine_property.py` (pure binding,
      100+ examples)
    - **Property 9: Scheduling request and Meeting state machine**
    - **Validates: Requirements 1.6, 1.7, 1.9, 1.10, 3.1, 3.2, 3.4, 4.2, 4.3, 4.5, 4.6, 4.7, 4.9, 5.1, 5.4, 5.6, 5.7, 6.1, 6.5, 10.1, 10.5, 10.6, 11.7, 11.8**
    - _Requirements: 1.6, 1.7, 1.9, 1.10, 3.1, 3.2, 3.4, 4.2, 4.3, 4.5, 4.6, 4.7, 4.9, 5.1, 5.4, 5.6, 5.7, 6.1, 6.5, 10.1, 10.5, 10.6, 11.7, 11.8_
  - [ ]* 12.8 Write stateful property test for lifecycle consistency
    - In `tests/services/test_scheduling_lifecycle_property.py` (pure binding)
    - **Property 11: Lifecycle consistency across scheduling sequences**
    - **Validates: Requirements 5.4, 5.7, 6.2, 10.2, 10.3, 10.12, 11.1, 11.4**
    - _Requirements: 5.4, 5.7, 6.2, 10.2, 10.3, 10.12, 11.1, 11.4_
  - [ ]* 12.9 Write stateful property test for one timeline entry per applied action
    - In `tests/services/test_scheduling_timeline_property.py` (pure binding)
    - **Property 12: One timeline entry per applied action**
    - **Validates: Requirements 11.1, 11.4, 11.5, 12.1, 12.2, 12.9**
    - _Requirements: 11.1, 11.4, 11.5, 12.1, 12.2, 12.9_

- [x] 13. Schemas, routers and application wiring
  - [x] 13.1 Add the Pydantic request and response schemas
    - In `app/schemas/scheduling.py` add the request models `SlotIn`,
      `MeetingFormatIn`, `SlotProposalIn`, `CounterProposalIn`, `SelectSlotIn`,
      `ReasonIn`, `OutcomeIn` (types only; counts, ranges and overlaps are
      checked by `slots.py` so every offending field is reported) and the
      **separate** response classes `SlotSelf`, `MeetingFormatSelf`,
      `SchedulingRequestSelf`, `MeetingSelf` and `SlotAdmin`,
      `MeetingFormatAdmin`, `SchedulingRequestAdmin` (with
      `notification_delivered`), `MeetingAdmin`, `MeetingOutcomeAdmin`; no `*Self`
      class defines a field carrying the write-up, blanked or otherwise; all
      instants serialize in UTC with `Z`
    - _Requirements: 2.1, 2.2, 2.5, 13.8_
  - [x] 13.2 Implement the HL_Admin scheduling router
    - Create `app/api/admin_scheduling.py` (prefix `/admin`, `require_role`
      HL_Admin) with `POST /admin/candidates/{record_id}/scheduling-requests`
      (the router **awaits** `pending.send()` and returns
      `notification_delivered`), `GET .../scheduling-requests`,
      `POST /admin/scheduling-requests/{id}/withdraw`, `.../counter-proposal/accept`,
      `.../counter-proposal/reject`, `POST /admin/meetings/{id}/outcome`,
      `GET /admin/meetings/pending-outcome` (declared before any `/{id}` route)
      and `GET /admin/meetings?day=&utc_offset_minutes=`; routers hold no
      business rules and register other notifications as FastAPI
      `BackgroundTask`s
    - _Requirements: 1.1, 1.13, 2.6, 2.8, 4.6, 4.7, 4.10, 5.1, 10.1, 10.13, 10.14, 13.1, 13.2_
  - [x] 13.3 Implement the Candidate and shared cancel routers
    - Create `app/api/candidate_scheduling.py` (prefix `/candidates/me`,
      `require_role` Candidate): `GET /scheduling-request`,
      `POST /scheduling-requests/{id}/select`,
      `POST /scheduling-requests/{id}/counter-proposal`,
      `POST /meetings/{id}/reschedule-request`; create `app/api/meetings.py`
      (prefix `/meetings`) with `POST /meetings/{id}/cancel` for HL_Admin or
      Candidate returning `MeetingAdmin` or `MeetingSelf` by role; Candidate
      routes never return `*Admin` schemas; notifications run as background tasks
      so the 3-second budget never waits on identity or email
    - _Requirements: 2.1, 2.7, 3.1, 4.1, 5.2, 6.1, 13.3, 13.5, 13.6, 13.7_
  - [x] 13.4 Register routers and wire the app
    - In `app/api/router.py` include the three new routers; in `app/main.py`
      store the delivery engine on `application.state.email_engine`, build the
      `SchedulingNotifier` (same `NOTIFIER` selector), the
      `ServiceRecipientResolver`, the `ReminderDispatcher` and the
      `ReminderTrigger`, and start and stop the trigger in `lifespan`; wire the
      `SchedulingService` and `OutcomeService` providers in `app/api/deps.py`;
      confirm no response, header or error body contains an internal service
      address
    - _Requirements: 8.8, 9.1, 9.11, 15.1, 15.4, 15.5, 15.7_
  - [ ]* 13.5 Write property test that Candidate-facing artifacts never carry the write-up
    - In `tests/services/test_candidate_visibility.py`, using a unique marker
      write-up, covering the `*Self` bodies, Candidate timeline view,
      notification data, rendered email subject and body, `.ics` files and
      Delivery_Records, plus recursive `*Self` schema introspection and the
      timeline `detail` key allow-list
    - **Property 18: Candidate-facing artifacts never carry the write-up**
    - **Validates: Requirements 2.5, 7.5, 9.12, 10.10, 10.11, 12.7, 12.10, 13.8**
    - _Requirements: 2.5, 7.5, 9.12, 10.10, 10.11, 12.7, 12.10, 13.8_
  - [ ]* 13.6 Write property test for the authorization matrix and row-level ownership
    - In `tests/api/test_scheduling_authorization.py`, including a service-layer
      call that bypasses the router dependency
    - **Property 19: Authorization matrix and row-level ownership**
    - **Validates: Requirements 2.3, 2.4, 3.5, 4.10, 5.8, 6.6, 10.8, 13.1, 13.2, 13.3, 13.4, 13.5, 13.7**
    - _Requirements: 2.3, 2.4, 3.5, 4.10, 5.8, 6.6, 10.8, 13.1, 13.2, 13.3, 13.4, 13.5, 13.7_
  - [ ]* 13.7 Write property test for the pending-outcome and day queries
    - In `tests/services/test_scheduling_queries.py`, over the pure predicate and
      day window
    - **Property 20: Pending-outcome and day queries**
    - **Validates: Requirements 10.13, 10.14**
    - _Requirements: 10.13, 10.14_
  - [ ]* 13.8 Write API example and edge-case tests
    - Unauthenticated and expired session -> 401; identity unavailable during
      Session resolution -> 503 `dependency_unavailable` with state unchanged and
      no retry; error bodies contain no host or port; timeline immutability,
      ordering and foreign-timeline rejection; Reminder appends no timeline
      entry; the 404/not-found and empty-list reads; the `current_status` field
      on conflicts
    - _Requirements: 1.8, 1.11, 2.7, 2.8, 12.5, 12.6, 12.8, 12.11, 12.12, 13.6, 13.10, 13.11, 15.5_

- [x] 14. Checkpoint - candidate-service backend green
  - Ensure all candidate-service, identity-service and shared tests pass (ruff
    check, ruff format --check, mypy, pytest) with no AWS environment present,
    ask the user if questions arise.

- [x] 15. Integration and smoke tests (Postgres, local sink, no AWS)
  - [ ]* 15.1 Write atomicity and fault-injection integration tests
    - Marked `integration`. Inject failures at flush, timeline append and commit
      for select, accept-counter, cancel, outcome and decline; assert full
      rollback (no Meeting, request status, Lifecycle_State, timeline entry or
      notification persisted or sent) and that a transition failure during
      outcome rolls back the whole submission
    - _Requirements: 3.8, 6.9, 9.9, 10.4, 10.9, 11.9, 12.3, 12.4_
  - [ ]* 15.2 Write concurrency and index integration tests
    - Marked `integration`. N parallel `select_slot` / `cancel` calls on one
      request leave exactly one applied and exactly one Meeting; the partial
      unique indexes reject a second open request and a second `Confirmed`
      Meeting; losing callers receive a conflict result
    - _Requirements: 1.7, 3.6_
  - [ ]* 15.3 Write the DB-bound stateful test for Properties 9, 11 and 12
    - In `tests/integration/test_scheduling_machine_db.py`, running the real
      `SchedulingService` and `OutcomeService` through the same invariants as the
      pure binding (25 examples, one transaction per step)
    - **Property 9: Scheduling request and Meeting state machine**
    - **Property 11: Lifecycle consistency across scheduling sequences**
    - **Property 12: One timeline entry per applied action**
    - **Validates: Requirements 3.6, 11.1, 11.4, 12.1, 12.3**
    - _Requirements: 3.6, 11.1, 11.4, 12.1, 12.3_
  - [ ]* 15.4 Write end-to-end flow tests to the LocalEmailSink
    - Marked `integration`, with a fake identity contact client: propose ->
      select -> reminder -> outcome approve and decline; counter-proposal accept
      and reject; admin and candidate reschedule; cancel by each side; assert the
      recorded emails (one `.ics` per party with the right method, UID and
      sequence), Delivery_Records, the Candidate-facing shapes and the 3-second,
      60-second and 5-minute latency bounds using a short local trigger interval
    - _Requirements: 3.1, 3.7, 4.11, 5.2, 5.5, 7.1, 7.2, 7.3, 7.8, 8.1, 8.7, 15.6_
  - [ ]* 15.5 Write query and review-queue integration tests
    - Marked `integration`. Pending-outcome and day queries in SQL match the
      pure predicate (Property 20 equivalence); a record cancelled back to
      `Under_Review` appears once in the review queue ordered by its latest
      entry; a decline withdraws an open request in the same transaction
    - _Requirements: 10.13, 10.14, 11.8, 12.11_
  - [ ]* 15.6 Write smoke tests for boundaries and local-first operation
    - No provider imports under `app/services/scheduling_*`; no `shared.email`
      bypass; no AI import reaches `meeting_outcome`; every Template loads in
      EN/AR/HE; the service adds no deployable service, compose entry or listener;
      `candidate-service` makes no database connection to another service and
      the suite passes with no AWS environment variables or endpoints reachable
    - _Requirements: 9.1, 9.3, 9.7, 13.9, 13.10, 15.1, 15.2, 15.4, 15.6_

- [x] 16. Frontend: HL_Admin and Candidate scheduling screens (EN/AR/HE, RTL)
  - [x] 16.1 Add scheduling types, API client, time helpers and i18n keys
    - Create `frontend/src/lib/scheduling/paths.ts`
      (`CANDIDATE_SCHEDULING_PATH = "/candidate/scheduling"`),
      `schedulingApi.ts` (axios calls through the shared `api` instance with
      **separate** TypeScript types `SchedulingRequestSelf`, `MeetingSelf` and
      `SchedulingRequestAdmin`, `MeetingAdmin`, `MeetingOutcomeAdmin`, so the
      Candidate types have no write-up field) and `time.ts`
      (`formatInstant(isoUtc, locale)` with `Intl.DateTimeFormat` and
      `timeZoneName: "short"`, `toUtcIso(localValue)`)
    - Add every `scheduling.*` key (labels, errors by category `validation`,
      `conflict`, `dependency_unavailable`, `generic`, slot-count messages,
      statuses, outcome form) with non-empty entries in `en.json`, `ar.json` and
      `he.json`; no display string is hard-coded
    - _Requirements: 14.3, 14.5, 14.6, 14.7, 14.8_
  - [x] 16.2 Add the query hooks, Zod schemas and error mapping
    - Create `frontend/src/lib/scheduling/useScheduling.ts` (TanStack Query hooks
      for each endpoint) and Zod schemas: proposal 2 to 5 slots, counter 1 to 5,
      duration 15 to 120, format by kind, reason up to 500, write-up 1 to 10000;
      map `error.code` to `scheduling.errors.<category>` following the
      `actionErrorKey` pattern in `AdminCandidateRecordPage.tsx`
    - _Requirements: 14.7, 14.8_
  - [x] 16.3 Build the shared scheduling form components
    - Under `frontend/src/components/scheduling/` add `SlotListEditor.tsx`,
      `SlotProposalForm.tsx` (React Hook Form + Zod; blocks submission before any
      request when the slot count is out of range and shows the translated allowed
      count while retaining entered values), `CounterProposalReview.tsx` and
      `OutcomeForm.tsx`; use logical Tailwind utilities (`ms-*`, `me-*`,
      `text-start`) so the existing `dir` switch mirrors the layout without a
      reload; forms keep their values and stay editable after an error
    - _Requirements: 14.1, 14.3, 14.4, 14.7, 14.8_
  - [x] 16.4 Build the HL_Admin scheduling panel
    - Add `AdminSchedulingPanel.tsx` (create a Slot_Proposal, review a
      Counter_Proposal, reschedule, cancel, record a Meeting_Outcome, show history,
      times converted to the viewer's time zone with the zone name) and embed it
      in `AdminCandidateRecordPage.tsx`
    - _Requirements: 14.1, 14.3, 14.5, 14.7_
  - [x] 16.5 Build the Candidate scheduling page and route
    - Add `frontend/src/pages/CandidateSchedulingPage.tsx` (view proposed slots,
      select a slot, submit one counter-proposal, request a reschedule, cancel; it
      imports only the `*Self` types and has no component that renders a write-up)
      and register `CANDIDATE_SCHEDULING_PATH` inside the existing
      `RouteGuard roles={["Candidate"]}` block in `App.tsx`
    - _Requirements: 14.2, 14.3, 14.5, 14.6, 14.7_
  - [ ]* 16.6 Write Frontend tests
    - Vitest and Testing Library: right controls per screen (14.1, 14.2); switching
      to `ar` or `he` sets `dir="rtl"` without a reload (14.4); `formatInstant`
      shows local time and zone name (14.5); the Candidate page renders no
      write-up (14.6); validation, conflict and dependency-unavailable errors show
      the translated category, keep values and leave the form editable (14.7);
      slot-count blocking sends no request (14.8); `locales.test.ts` enforces
      `scheduling.*` parity across en/ar/he (14.3)
    - _Requirements: 14.1, 14.2, 14.3, 14.4, 14.5, 14.6, 14.7, 14.8_

- [x] 17. Documentation
  - [x] 17.1 Update service documentation
    - Update the `candidate-service` and `identity-service` `README.md` with the
      new endpoints, the `IDENTITY_INTERNAL_API_KEY` contract (the `/internal`
      path must not be routed publicly), the Reminder mechanism and its settings,
      and how to inspect `.ics` attachments in the `LocalEmailSink`; confirm every
      new key is in the matching `.env.example` with its local default and no AWS
      key
    - _Requirements: 8.8, 15.2, 15.3_

- [x] 18. Final checkpoint - all services and Frontend green, local and no AWS
  - Ensure `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy .`
    and `uv run pytest` pass for `candidate-service`, `identity-service` and
    `backend/shared`, and that the Frontend checks pass, all with no AWS
    environment present and no new service. Ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional (tests) and can be skipped for a faster
  MVP, but the invariants they validate - slot and format validity, the single
  state machine with the cause-gated cancel edge, one timeline entry per
  action, atomic transactions, at-most-once Reminders, `.ics` round trip and
  sequence progression, idempotent single-path notifications, the Candidate
  never receiving the write-up, and server-side authorization - should not be
  skipped for production.
- Each task cites the requirement clauses it implements; property sub-tasks also
  name the design property and the requirements it validates.
- Pure properties run with no database; integration tests are marked
  `integration` and skipped when `DATABASE_URL` is unset.
- Design test files are split per property group (for example
  `test_slots_validation.py`) so independent test tasks can run in parallel
  without editing the same file.
- The pure helper module for decline-time withdrawal is named
  `app/services/scheduling_data.py`; the design referred to it as
  "scheduling.py's data module".
- Known design trade-offs carried into implementation (see the design's
  "Design decisions that clarify the requirements"): a direct approve or decline
  while a Meeting is `Confirmed` only suppresses Reminders and does not complete
  the Meeting (decision 2, may need a requirements change); notifications are
  not durable across a crash between commit and send; a Reminder already claimed
  may still be delivered shortly after a cancel.
- No AWS is provisioned or contacted. The cloud scheduler/queue and SES sender
  remain configuration-only slots deferred to `infra-baseline` (spec 12).

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1", "3.1", "3.2", "3.4", "6.1", "8.1", "16.1"] },
    { "id": 1, "tasks": ["1.2", "2.2", "3.3", "5.1", "6.2", "6.3", "6.4", "6.5", "6.6", "7.1", "7.2", "8.3", "10.1", "16.2"] },
    { "id": 2, "tasks": ["1.3", "1.4", "5.2", "7.3", "7.4", "8.2", "10.2", "12.1", "12.6", "13.1", "16.3"] },
    { "id": 3, "tasks": ["5.3", "8.4", "10.3", "12.7", "12.8", "12.9", "16.4", "16.5"] },
    { "id": 4, "tasks": ["10.4", "11.1", "16.6"] },
    { "id": 5, "tasks": ["10.5", "10.6", "10.7", "11.2", "12.2"] },
    { "id": 6, "tasks": ["11.3", "11.4", "12.3", "12.5"] },
    { "id": 7, "tasks": ["12.4"] },
    { "id": 8, "tasks": ["13.2", "13.3"] },
    { "id": 9, "tasks": ["13.4"] },
    { "id": 10, "tasks": ["13.5", "13.6", "13.7", "13.8", "15.1", "15.2", "15.3", "15.4", "15.5", "15.6"] },
    { "id": 11, "tasks": ["17.1"] }
  ]
}
```
