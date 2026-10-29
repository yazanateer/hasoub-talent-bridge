# Implementation Plan

**Status:** approved (2026-10-25)

## Overview

This plan implements the reusable transactional-email capability as **shared
technical code** in `backend/shared/email/`, then wires it into the two
Owning_Services (`identity-service`, `candidate-service`) through their existing
notification seams — **without changing any protocol signature, creating a sixth
service, or accessing another service's database**. It follows the approved
design: one narrow `EmailSender` interface with a `LocalEmailSink` default and a
documented-only `SesEmailSender` slot; a `TemplateRenderer` with EN/AR/HE assets
and an `en` `Default_Locale` fallback with RTL for `ar`/`he`; a `DeliveryEngine`
owning the `Queued → Accepted → Sent`/terminal `Failed` state machine,
idempotency within the `Dedup_Window`, and bounded retry to `Max_Attempts`; a
`DeliveryStore` protocol with an in-memory implementation plus a shared
technical `DeliveryRecordMixin` each service maps onto its own schema; and a
`DeliveryLogSink` emitting `Delivery_Record`s to the local logging sink. Each
Owning_Service adds a new config-selected adapter alongside its existing
`Logging*` implementation, keeping the `Logging*` one as the fallback.

Implementation language is **Python 3.12 (uv)**, per the design and steering.
The only new dependency is **Hypothesis** (MPL-2.0) for property tests; the
`LocalEmailSink` and templating use the standard library (`smtplib`/`email`,
`string.Template`), and `httpx` (already a `candidate-service` runtime
dependency) is reused for recipient resolution. No AGPL package is introduced.
This spec provisions and contacts **no AWS resource** (no SES/SQS/S3/CloudWatch/
Sentry/Terraform/ECS); SES remains a documented configuration-only slot.

Each task builds only on earlier ones and ends wired into an importable surface;
test-first where practical. Property-based tests use Hypothesis
(`@settings(max_examples=100)`), tagged
`# Feature: transactional-email, Property {n}: {text}`, one property-based test
per correctness property. Pure logic (renderer, selector, engine with the
in-memory store, adapter message construction) runs with **no `DATABASE_URL`**;
persistence-spanning and end-to-end flows are marked `integration` and skipped
when `DATABASE_URL` is unset, following each service's existing `requires_db`
pattern. No test contacts AWS or sends real email.

Task completion criteria:

- **Shared package** (`backend/shared/email/`) — validated through each
  consuming service's suite below; the shared code imports no owning-service
  domain module and declares no domain table.
- **Per-service (backend)** — complete only when, run from that service's
  directory (`backend/services/identity-service/` or
  `backend/services/candidate-service/`), all of `uv run ruff check .`,
  `uv run ruff format --check .`, `uv run mypy .`, `uv run pytest` pass with no
  AWS environment present.
- **Cross-service** — the candidate↔identity resolution task additionally
  passes the typed-client contract test against `identity-service`'s OpenAPI
  shape, and the end-to-end flows drive each owning service to the
  `LocalEmailSink`.

## Tasks

- [x] 1. Establish the shared value objects and the narrow EmailSender interface
  - [x] 1.1 Create `PreparedMessage` and `RenderedMessage` value objects
    - Add `backend/shared/email/messages.py` with frozen dataclasses:
      `PreparedMessage` (recipient_email `str | None`, template_id, typed `data`
      mapping of display strings only, locale `str | None`, idempotency_key,
      correlation_ref, optional actor_id) and `RenderedMessage`
      (recipient_email, subject, body, `direction` `"ltr"|"rtl"`,
      idempotency_key, correlation_ref, actor_id); a `Locale` alias validated
      against `{en, ar, he}`; no user-facing display string defined outside a
      template
    - _Requirements: 1.1, 7.4, 7.6_
  - [x] 1.2 Define the `EmailSender` interface and `SendOutcome`
    - Add `backend/shared/email/interface.py` with the `EmailSender` Protocol
      exposing a single `name` and one async `send(message: RenderedMessage) ->
      SendOutcome`; model `SendOutcome` as accepted / sent / transient-failure /
      terminal-failure so `send` never raises for a transient delivery problem
      (the engine decides retry); no provider-specific surface and no bulk/
      marketing operation
    - _Requirements: 1.2, 2.1, 1.5_
  - [ ]* 1.3 Unit test the single-operation surface and value-object invariants
    - Assert `EmailSender` exposes exactly one send operation (and no bulk/
      marketing op), that the value objects are frozen, and that `Locale`
      rejects values outside `{en, ar, he}`; no DB
    - _Requirements: 1.2, 1.5, 7.4_

- [x] 2. Implement the TemplateRenderer and EN/AR/HE template assets
  - [x] 2.1 Add per-template EN/AR/HE assets for the three templates
    - Create `backend/shared/email/templates/<id>/{en,ar,he}.*` for
      `verification`, `password_reset` and `candidate_decline`, each a
      `string.Template` subject+body carrying only localized display strings and
      the typed placeholders (`verify_url`, `reset_url`, `decline_message`); no
      user-facing string hardcoded in logic
    - _Requirements: 7.1, 7.4_
  - [x] 2.2 Implement `TemplateRenderer` with locale fallback, RTL and exact embedding
    - Add `backend/shared/email/templates.py` with a `TemplateRegistry` and
      `TemplateRenderer.render(prepared) -> RenderedMessage`: select the language
      by `Recipient_Locale` when it is `en`/`ar`/`he`, fall back to
      `Default_Locale` `en` when absent/unsupported, set `direction` to `rtl` for
      `ar`/`he` and `ltr` for `en`, embed every link/token so the value is
      preserved exactly and safely, and raise `UnknownTemplateError(template_id)`
      for an unregistered id; register `verification`, `password_reset`,
      `candidate_decline`
    - _Requirements: 1.4, 7.2, 7.3, 7.5, 7.6_
  - [ ]* 2.3 Property test for exact embedding
    - **Property 4: Embedded tokens and links are preserved exactly**
    - **Validates: Requirements 3.2, 4.2, 7.6**
    - _Requirements: 3.2, 4.2, 7.6_
  - [ ]* 2.4 Property test for locale selection with the en fallback
    - **Property 11: Locale selection matches the recipient with an en fallback**
    - **Validates: Requirements 7.2, 7.3, 3.5, 4.5, 5.5, 8.4**
    - _Requirements: 7.2, 7.3, 3.5, 4.5, 5.5, 8.4_
  - [ ]* 2.5 Example tests for EN/AR/HE presence and RTL direction
    - Assert each template id has `en`/`ar`/`he` assets, that `ar`/`he` render
      with `rtl` and `en` with `ltr`, and that an unknown template id raises an
      error naming it; no DB
    - _Requirements: 7.1, 7.5, 1.4_

- [x] 3. Implement the LocalEmailSink and the startup sender selector
  - [x] 3.1 Implement `LocalEmailSink`
    - Add `backend/shared/email/senders/local.py` implementing `EmailSender`:
      capture and record every outbound `RenderedMessage` with its outcome
      in-process or against a local SMTP sink via stdlib `smtplib` (mode chosen
      by config), open no AWS connection and send no real email, and expose a
      `recorded` accessor for tests
    - _Requirements: 2.3, 11.1_
  - [x] 3.2 Implement `build_email_sender` and the documented SES slot
    - Add `backend/shared/email/senders/__init__.py` with
      `build_email_sender(settings) -> EmailSender` returning the `LocalEmailSink`
      for `EMAIL_SENDER=local` (the default), and raising at startup with a
      message naming `EMAIL_SENDER` for an absent/unknown value and for the
      reserved `ses` value so no send operation is reachable; add
      `backend/shared/email/senders/ses.py` as a **documented, not-implemented**
      `SesEmailSender` slot so enabling SES is a later configuration change only
    - _Requirements: 2.2, 2.4, 2.5, 2.6, 2.8_
  - [ ]* 3.3 Integration test that the local sink opens no network and records messages
    - Assert `LocalEmailSink` records each `RenderedMessage` + `Delivery_State`
      inspectably with no AWS/SMTP connection opened and no real email sent
    - **Property 15: The local sink records every outbound message and state**
    - **Validates: Requirements 11.1, 11.4**
    - _Requirements: 2.3, 11.1, 11.4_

- [x] 4. Define the delivery state, store protocol and shared bookkeeping mixin
  - [x] 4.1 Implement `DeliveryState`/`DeliveryStatus` and the in-memory `DeliveryStore`
    - Add `backend/shared/email/store.py` with the `DeliveryStatus` enum
      (`Queued`/`Accepted`/`Sent`/`Failed`), the `DeliveryState` dataclass (no
      plaintext-token field; idempotency_key, status, attempts, correlation_ref,
      timestamps), the `DeliveryStore` Protocol (`find_active(key, within_seconds)`,
      `upsert(state)`) and a process-local in-memory implementation for unit
      tests that run with no `DATABASE_URL`
    - _Requirements: 6.1, 9.3, 10.2_
  - [x] 4.2 Define the shared `DeliveryRecordMixin` (table shape only)
    - Add `backend/shared/email/models.py` with a declarative `DeliveryRecordMixin`
      (id, indexed idempotency_key, status, bounded attempts, template_id,
      minimized recipient_ref, correlation_ref, optional actor_id, outcome
      summary, timestamps) carrying **no** `Base`, no domain field, no plaintext
      token and no `Internal_Content`; each service maps it onto its own schema
      later
    - _Requirements: 10.2, 10.4, 12.5_

- [x] 5. Implement the DeliveryEngine state machine, idempotency and bounded retry
  - [x] 5.1 Implement `DeliveryEngine.submit`
    - Add `backend/shared/email/engine.py`: validate recipient email / template
      id / idempotency key and reject naming each missing field (and propagate
      `UnknownTemplateError`) **before** any `Send_Attempt`; dedup via the store
      within `Dedup_Window` so at most one recipient-visible email per key; set
      state `Queued → Accepted → Sent` on confirmed handoff; retry transient
      failures up to `Max_Attempts` preserving the key, then terminal `Failed`;
      treat `Sent`/`Failed` as final; never raise for a delivery failure, never
      retain a plaintext token past a terminal state, and never signal rollback
      to the caller
    - _Requirements: 1.1, 1.3, 6.2, 6.3, 6.4, 6.5, 6.7, 9.1, 9.2, 9.4, 9.5, 9.6_
  - [ ]* 5.2 Property test that a valid send renders and hands off exactly one message
    - **Property 1: A valid send renders and hands off exactly one message**
    - **Validates: Requirements 1.1, 3.1, 4.1, 5.1**
    - _Requirements: 1.1, 3.1, 4.1, 5.1_
  - [ ]* 5.3 Property test that missing fields / unknown templates are rejected with no Send_Attempt
    - **Property 2: Missing required fields and unknown templates are rejected with no Send_Attempt**
    - **Validates: Requirements 1.3, 1.4**
    - _Requirements: 1.3, 1.4_
  - [ ]* 5.4 Property test for the state lifecycle and terminal finality
    - **Property 9: Delivery_State is always one of the four and terminal states are final**
    - **Validates: Requirements 6.1, 6.2, 6.3, 6.7**
    - _Requirements: 6.1, 6.2, 6.3, 6.7_
  - [ ]* 5.5 Property test for idempotency bounds and key-preserving bounded retry
    - **Property 13: Idempotency bounds recipient-visible emails and preserves the key across bounded retries**
    - **Validates: Requirements 9.1, 9.2, 9.4, 9.5, 9.6, 6.4, 6.5**
    - _Requirements: 9.1, 9.2, 9.4, 9.5, 9.6, 6.4, 6.5_
  - [ ]* 5.6 Property test that a plaintext token is not retained past a terminal state
    - **Property 5: Plaintext tokens are not retained past a terminal state and never logged outside dev reveal**
    - **Validates: Requirements 3.3, 4.3, 12.2**
    - _Requirements: 3.3, 4.3, 12.2_
  - [ ]* 5.7 Property test that an email-path failure never rolls back the committed transaction
    - **Property 10: An email-path failure never rolls back the committed transaction**
    - **Validates: Requirements 6.6, 10.5**
    - _Requirements: 6.6, 10.5_

- [x] 6. Implement the DeliveryLogSink observability seam
  - [x] 6.1 Implement `DeliveryLogSink`
    - Add `backend/shared/email/observability.py` emitting a `Delivery_Record`
      per attempt to the Platform's **local** logging sink, carrying the outcome,
      resulting `Delivery_State`, correlation reference, timestamp and the acting
      actor where present; never log a plaintext token outside the dev-reveal
      path, never log sensitive body content when the active sender is not the
      `LocalEmailSink`, and exclude every `Internal_Content` value; wire the
      engine to record through this seam
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.6_
  - [ ]* 6.2 Property test that every completed attempt records a minimal Delivery_Record
    - **Property 14: Every completed attempt records a minimal Delivery_Record**
    - **Validates: Requirements 12.1, 12.3, 12.5**
    - _Requirements: 12.1, 12.3, 12.5_

- [x] 7. Shared configuration and the interface-conformance suite
  - [x] 7.1 Add the shared `EmailSettings`
    - Add an `EmailSettings` model (consumed by both services) for `EMAIL_SENDER`
      (default `local`), `EMAIL_DEDUP_WINDOW_SECONDS` (`600`),
      `EMAIL_MAX_ATTEMPTS` (`3`), `EMAIL_LINK_BASE_URL`
      (`http://localhost:5173`), `EMAIL_LOCAL_SINK_MODE` (`console`) and
      `EMAIL_LOCAL_SMTP_URL` (`smtp://localhost:1025`), each with a default so no
      key's absence blocks local dev and no AWS key exists
    - _Requirements: 2.7, 9.3, 11.5_
  - [ ]* 7.2 Build the parametrized `EmailSender` conformance suite
    - Add a single parametrized conformance suite every `EmailSender` must
      satisfy (run now against `LocalEmailSink`; the documented `SesEmailSender`
      slot added later), validating the identical `RenderedMessage`/outcome
      contract
    - **Property 3: Exactly one config-selected implementation; unknown/absent selector fails startup; swap preserves the contract**
    - **Validates: Requirements 2.2, 2.4, 2.5**
    - _Requirements: 2.2, 2.4, 2.5, 11.5_
  - [ ]* 7.3 Smoke test for defaults, no-AWS and the boundary
    - Assert `EMAIL_SENDER` defaults to `local`, the full suite passes with AWS
      env unset opening no AWS/SMTP connection, and `backend/shared/email`
      imports no owning-service domain module, declares no domain table and is
      not a deployable service
    - **Validates: Requirements 1.6, 2.6, 10.1, 10.2, 10.4, 11.2, 11.3**
    - _Requirements: 2.6, 11.2, 11.3_

- [x] 8. Checkpoint - shared Email_Capability complete and locally green with no AWS
  - Ensure all shared-capability tests pass with no AWS credentials or AWS
    environment present. Ask the user if questions arise.

- [x] 9. Promote backend/shared to an installable uv package and wire consumer build + CI
  - [x] 9.1 Promote `backend/shared/` to an installable uv package
    - Add `backend/shared/pyproject.toml` declaring the distribution
      `hasoub-shared-notifications` with import root `shared`,
      `requires-python = ">=3.12,<3.13"`, the `hatchling` build backend
      (`[tool.hatch.build.targets.wheel] packages = ["shared"]`), runtime
      dependencies limited to `sqlalchemy[asyncio]>=2` and `pydantic>=2`, and its
      own dev group (`ruff`, `mypy`, `pytest`, `pytest-asyncio`, `hypothesis`) so
      the package is independently checkable from `backend/shared/`; perform the
      one-time move of the existing `email/` tree under a `shared/` package dir
      so it imports as `shared.email` (add `backend/shared/shared/__init__.py`);
      confirm **no** module is renamed and **no** `shared.email.*` import path
      used by tasks 1–8 changes; keep the existing `README.md` boundary doc
    - _Requirements: 10.1, 10.2, 10.4_
  - [x] 9.2 Declare the `../../shared` path dependency in both consuming services
    - Add `hasoub-shared-notifications` to `dependencies` and a
      `[tool.uv.sources]` entry
      `hasoub-shared-notifications = { path = "../../shared", editable = true }`
      in `backend/services/identity-service/pyproject.toml` and
      `backend/services/candidate-service/pyproject.toml`, then run `uv sync` in
      each so its `uv.lock` records the path dependency; leave the three
      non-consuming services (`job-service`, `application-service`,
      `ai-matching-service`) and the repo root untouched; verify
      `uv run python -c "import shared.email"` succeeds from each consuming
      service with no network and no AWS
    - _Requirements: 2.6, 2.7, 11.2_
  - [x] 9.3 Change the Docker build for the two consuming services to context `backend/`
    - Update `backend/services/identity-service/Dockerfile` and
      `backend/services/candidate-service/Dockerfile` to the `backend/`-context
      layout that copies **only** `shared/` plus that service's own directory
      (no sibling service source), preserving the staged
      `uv sync --frozen --no-install-project` dependency-cache layer and the slim
      runtime stage with the correct `EXPOSE`/port; add a context-root
      `backend/.dockerignore` excluding the three sibling services and build
      noise (`.venv`, `.git`, `.env`, `__pycache__`, test/cache dirs); update any
      compose/build invocation to pass `-f services/<svc>/Dockerfile` with
      context `./backend`; satisfy the invariant — shared resolvable, this
      service's source present, no other service's source present; leave the
      three non-consuming services' Dockerfiles and contexts unchanged
    - _Requirements: 10.1_
  - [x] 9.4 Narrow CI fan-out and add a dedicated shared job
    - In `.github/workflows/ci.yml` narrow the `backend/shared/**` paths-filter
      fan-out so a shared change triggers the Backend Check Chain for **only**
      `identity-service` and `candidate-service` (not `job-service`,
      `application-service` or `ai-matching-service`), and add a dedicated
      `shared` job running
      `uv run ruff check . && uv run ruff format --check . && uv run mypy . && uv run pytest -q`
      from `backend/shared/` with `cache-dependency-glob: backend/shared/uv.lock`;
      keep each consuming service's per-service `cache-dependency-glob`
      (`backend/services/<svc>/uv.lock`, which now records the path dependency);
      keep repo-wide tooling (`.github/workflows/ci.yml`, `backend/.python-version`)
      fanning out to all five services
    - _Requirements: 10.1_
  - [ ]* 9.5 Boundary and independent-build smoke check
    - Assert each consuming service's build/image contains `shared.email` and its
      OWN app package but **no** sibling service module, and that
      `backend/shared` declares no ORM `Base`/concrete table and imports no
      owning-service module — proving no sixth service and no domain logic in
      shared; note that tasks 10.4 and 12.4, which map the shared
      `DeliveryRecordMixin` onto each service's own `Base`, depend on this
      package being installable, while each service's bookkeeping still lives in
      its own schema with its own Alembic revision (unchanged)
    - _Requirements: 10.1, 10.2, 10.4_

- [x] 10. Integrate the capability into identity-service
  - [x] 10.1 Add the shared `EmailSettings` keys to identity config and `.env.example`
    - Extend `backend/services/identity-service/app/core/config.py` with the
      shared email keys and a `TOKEN_NOTIFIER` selector (`logging`|`email`,
      default `logging`); add Hypothesis to the dev/test group; document every
      new key with a non-secret placeholder in the identity `.env.example` and
      commit no secret and no AWS key
    - _Requirements: 2.7, 8.5_
  - [x] 10.2 Add the additive `preferred_locale` field with one Alembic revision
    - Add an additive `preferred_locale` (default `en`) to the account model and
      to the `AccountRead` representation and the account-resolution read, then
      generate **one** reviewed Alembic revision in identity's
      `alembic/versions/` and `uv run alembic upgrade head`
    - _Requirements: 8.5_
  - [x] 10.3 Implement `EmailTokenNotifier` (existing `TokenNotifier` signature)
    - Add `EmailTokenNotifier` to
      `identity-service/app/services/notifications.py` implementing the
      **unchanged** `TokenNotifier` protocol: map `email` + `token` into a
      `verification`/`password_reset` `PreparedMessage` and submit through the
      `DeliveryEngine`; derive a fresh per-event idempotency key so a resend is a
      distinct message; perform **no** account-existence check for password reset
      so non-disclosure holds; leave `LoggingTokenNotifier` in place
    - _Requirements: 3.1, 3.2, 3.4, 4.1, 4.2, 4.4_
  - [x] 10.4 Persist identity bookkeeping via the shared mixin with one Alembic revision
    - Add `identity-service/app/models/email_delivery.py` mapping the shared
      `DeliveryRecordMixin` onto identity's own `Base`/schema, back a
      SQLAlchemy-backed `DeliveryStore` on identity's session, and generate
      **one** reviewed Alembic revision for the table; `uv run alembic upgrade
      head`
    - _Requirements: 9.3, 10.4, 12.1_
  - [x] 10.5 Wire the `TOKEN_NOTIFIER` selector in `app/main.py`
    - Build one sender via `build_email_sender`, construct the `DeliveryEngine`
      with identity's store/log sink, and select `EmailTokenNotifier` when
      `TOKEN_NOTIFIER=email` (else `LoggingTokenNotifier`) in
      `identity-service/app/main.py`, keeping the dev-reveal fallback and
      reading `EMAIL_LINK_BASE_URL` from config
    - _Requirements: 3.3, 4.3, 3.5, 4.5_
  - [ ]* 10.6 Property test that resend-verification is a distinct message delivering the new token
    - **Property 6: Resend-verification is a distinct message delivering the new token**
    - **Validates: Requirements 3.4**
    - _Requirements: 3.4_
  - [ ]* 10.7 Property test that the capability sends only what it is given (no account lookup)
    - **Property 8: The capability sends only what it is given**
    - **Validates: Requirements 10.3, 4.4**
    - _Requirements: 10.3, 4.4_
  - [ ]* 10.8 End-to-end test: verification and reset through identity to the LocalEmailSink
    - Drive `send_verification` and `send_password_reset` with
      `TOKEN_NOTIFIER=email` and `EMAIL_SENDER=local`, asserting the recorded
      `RenderedMessage` + `Delivery_State`; marked `integration`, skipped when
      `DATABASE_URL` is unset; no AWS, no real email
    - _Requirements: 3.1, 4.1, 11.4_

- [x] 11. Checkpoint - identity-service integration complete and locally green with no AWS
  - Ensure `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy
    .` and `uv run pytest` pass for identity-service with no AWS environment
    present. Ask the user if questions arise.

- [x] 12. Integrate the capability into candidate-service
  - [x] 12.1 Add the shared `EmailSettings` keys to candidate config and `.env.example`
    - Extend `backend/services/candidate-service/app/core/config.py` with the
      shared email keys and extend the existing `NOTIFIER` selector to accept
      `email` (keeping `logging`); add Hypothesis to the dev/test group; document
      every new key with a non-secret placeholder in the candidate `.env.example`
      (reusing the existing `IDENTITY_SERVICE_BASE_URL`), committing no secret
      and no AWS key
    - _Requirements: 2.7, 8.1, 8.5_
  - [x] 12.2 Extend `IdentityClient` / add `RecipientResolver` for email + locale
    - Extend `candidate-service/app/clients/identity.py` with an
      account-resolution read returning `ResolvedRecipient(email, locale)` by
      `account_id` through identity's published contract (default `en` when
      identity omits the locale), and a thin `RecipientResolver` returning `None`
      when the address cannot be resolved; never read identity's database and
      never expose its internal address in a returned value
    - _Requirements: 8.1, 8.2, 8.4, 8.5_
  - [x] 12.3 Implement `EmailDeclineNotifier` (existing `Notifier` signature)
    - Add `EmailDeclineNotifier` to
      `candidate-service/app/services/notifications.py` implementing the
      **unchanged** `Notifier` protocol: resolve the recipient via
      `RecipientResolver`, build a `candidate_decline` `PreparedMessage` carrying
      **only** the `Decline_Message` (no `Internal_Content`), and submit through
      the `DeliveryEngine`; an unresolved address yields a terminal `Failed` with
      no `Send_Attempt` and never rolls back the committed decline; leave
      `LoggingNotifier` in place
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 8.3, 10.3, 10.5_
  - [x] 12.4 Persist candidate bookkeeping via the shared mixin with one Alembic revision
    - Add `candidate-service/app/models/email_delivery.py` mapping the shared
      `DeliveryRecordMixin` onto candidate's own `Base`/schema, back a
      SQLAlchemy-backed `DeliveryStore` on candidate's session, and generate
      **one** reviewed Alembic revision for the table; `uv run alembic upgrade
      head`
    - _Requirements: 9.3, 10.4, 12.1_
  - [x] 12.5 Wire the `NOTIFIER=email` selector in `app/main.py`
    - Build one sender via `build_email_sender`, construct the `DeliveryEngine`
      with candidate's store/log sink and the `RecipientResolver`, and select
      `EmailDeclineNotifier` when `NOTIFIER=email` (else `LoggingNotifier`) in
      `candidate-service/app/main.py`
    - _Requirements: 5.1, 8.1_
  - [ ]* 12.6 Property test that a decline carries only the Decline_Message and never Internal_Content
    - **Property 7: A decline carries only the Decline_Message and never Internal_Content**
    - **Validates: Requirements 5.2, 5.3, 12.4**
    - _Requirements: 5.2, 5.3, 12.4_
  - [ ]* 12.7 Contract test for recipient resolution; unresolved → terminal Failed, no rollback
    - Verify `RecipientResolver`/`IdentityClient` against identity's OpenAPI
      shape with a stub fixture (and a resolution-failure fixture), asserting
      email+locale resolution by `account_id` through the contract (never the
      database) and that an unresolved address records a terminal `Failed` with
      no `Send_Attempt` and leaves the committed decline unchanged; no real
      identity-service and no AWS required
    - **Property 12: Recipient resolution uses the contract; an unresolved address is terminal Failed with no rollback**
    - **Validates: Requirements 8.1, 8.3**
    - _Requirements: 8.1, 8.2, 8.3_
  - [ ]* 12.8 End-to-end test: decline through candidate to the LocalEmailSink
    - Drive `notify_decline` with `NOTIFIER=email` and `EMAIL_SENDER=local`,
      asserting the recorded `RenderedMessage` (only the `Decline_Message`) +
      `Delivery_State`; marked `integration`, skipped when `DATABASE_URL` is
      unset; no AWS, no real email
    - _Requirements: 5.1, 10.1, 11.4_

- [x] 13. Final checkpoint - both services green, local sender, no AWS
  - Ensure the identity-service and candidate-service suites (`uv run ruff check
    .`, `uv run ruff format --check .`, `uv run mypy .`, `uv run pytest`) both
    pass with no AWS environment present, and that the shared package imports no
    owning-service domain module and no sixth service exists. Ask the user if
    questions arise.

## Notes

- Tasks marked with `*` are optional (tests) and can be skipped for a faster
  MVP, but the invariants — one narrow config-selected send surface, exact token/
  link embedding, locale selection with the `en` fallback and RTL, the
  `Queued/Accepted/Sent/Failed` lifecycle with terminal finality, idempotency
  within the `Dedup_Window` and key-preserving bounded retry, no plaintext token
  retained past a terminal state, a decline carrying only the `Decline_Message`,
  durability (an email-path failure never rolls back the committed transaction),
  recipient resolution through the contract (never another service's DB), and
  the no-AWS / no-sixth-service / no-domain-logic-in-shared boundaries — are
  validated by these property, integration, contract and smoke tests and should
  not be skipped for production.
- Each task references the specific acceptance criteria it implements for
  traceability; property sub-tasks additionally name the design property and the
  requirements it validates.
- Pure properties (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15) run without a
  database against the in-memory `DeliveryStore`; persistence-spanning and
  end-to-end flows (the service integration and the Property 12 contract test)
  are marked `integration` and skipped when `DATABASE_URL` is unset, per each
  service's `conftest.py` `requires_db` pattern.
- The shared `Email_Capability` holds only technical code; each Owning_Service
  persists its own bookkeeping in its own schema via the shared
  `DeliveryRecordMixin`, and `candidate-service` resolves email + locale only
  through `identity-service`'s published contract — never its database.
- `backend/shared/` is promoted (task 9) to an installable uv package
  (`hasoub-shared-notifications`, import root `shared.email`) that each consuming
  service declares as an editable `[tool.uv.sources]` path dependency on
  `../../shared` and **vendors into its own image** — it is a compile-time
  library, not a sixth running service, and adds no shared runtime process or
  datastore. Task 9 therefore precedes the identity (task 10) and candidate
  (task 12) integrations, since `shared.email` must be installable before either
  service can import it or map the `DeliveryRecordMixin` (tasks 10.4, 12.4) onto
  its own `Base`.
- Task 9 **supersedes, for the two consuming services only**, the
  `microservices-foundation` self-contained-build-context decision: identity and
  candidate move their Docker build context to `backend/` and copy `shared/` +
  their own directory (no sibling source), while `job-service`,
  `application-service` and `ai-matching-service` keep their own-directory
  context and depend on nothing in shared.
- No AWS is provisioned or contacted; `SesEmailSender` remains a documented
  configuration-only slot wired later by `infra-baseline` (spec 12), and
  `Delivery_Record`s route through the shared local logging sink so CloudWatch/
  Sentry are wired later without changing logging calls.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "1.2", "2.1"] },
    { "id": 1, "tasks": ["1.3", "2.2", "4.1", "4.2", "7.1"] },
    { "id": 2, "tasks": ["2.3", "2.4", "2.5", "3.1", "5.1"] },
    { "id": 3, "tasks": ["3.2", "5.2", "5.3", "5.4", "5.5", "5.6", "5.7", "6.1"] },
    { "id": 4, "tasks": ["3.3", "6.2", "7.2", "7.3"] },
    { "id": 5, "tasks": ["9.1"] },
    { "id": 6, "tasks": ["9.2", "9.3", "9.4"] },
    { "id": 7, "tasks": ["9.5", "10.1", "10.2", "12.1", "12.2"] },
    { "id": 8, "tasks": ["10.3", "10.4", "12.3", "12.4"] },
    { "id": 9, "tasks": ["10.5", "10.6", "10.7", "12.5", "12.6", "12.7"] },
    { "id": 10, "tasks": ["10.8", "12.8"] }
  ]
}
```
