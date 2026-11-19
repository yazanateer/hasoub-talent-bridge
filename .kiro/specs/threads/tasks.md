# Implementation Plan: Threads

**Status:** approved (2026-11-19)

## Overview

Threads are implemented inside the two services that already own their anchors.
`candidate-service` owns Candidate_Threads. `job-service` owns Referrer_Threads.
`identity-service` gets one additive contract. No new service, no AWS resource,
no SQS. Languages are fixed by the design: Python 3.12 (FastAPI, SQLAlchemy 2
async, Alembic, pytest) for the backend and TypeScript (React 19, TanStack
Query, RHF + Zod, react-i18next, Vitest) for the frontend.

Order follows design section 36: identity contract, candidate-service,
job-service, durable notification batching, email templates, erasure,
privacy/AI-path tests, frontend, i18n/RTL/polling, end-to-end tests, final
validation.

Conventions for every task:

- Backend paths are relative to `backend/services/<service>/` and follow
  `structure.md`: routers in `app/api/`, logic in `app/services/`, outbound
  calls only in `app/clients/`, models in `app/models/`, schemas in
  `app/schemas/`, workers in `app/worker/`.
- A task that changes a service's schema adds exactly one Alembic revision in
  that service's `alembic/`, generated with autogenerate and reviewed by hand.
  Apply it to an empty database to prove it runs alone.
- Never import across services and never place thread entities in
  `backend/shared/`.
- Every new setting goes into the owning service's `.env.example`.
- Every user-facing frontend string uses `t('threads.*')` keys with EN, AR and
  HE entries.
- A backend task is done when `uv run ruff check .`, `uv run ruff format
  --check .`, `uv run mypy .` and `uv run pytest` pass in each affected
  service. A frontend task is done when `npm run lint && npm run format:check
  && npm run typecheck && npm run test && npm run build` pass in `frontend/`.
- The design has no Correctness Properties section, so there are no
  property-test tasks. The invariants that the requirements call "properties"
  (round trip, ordering, count, conservation) are covered by example-based
  and parametrised tests.

## Tasks

- [x] 1. Identity-service: HL notification recipients contract
  - [x] 1.1 Add the additive HL_Notification_Recipients internal contract
    - In `identity-service`, add a service-layer query for Active HL_Admin Accounts and a schema returning only `account_id`, `email`, `locale` per recipient
    - Add the internal-caller-only endpoint in `app/api/`, protected by the existing internal-credential dependency; reject Session callers of any Role and missing or invalid credentials with unauthenticated or forbidden and no data
    - Return an empty list when there is no Active HL_Admin
    - Leave every existing contract's request and response behavior unchanged
    - Publish the endpoint in the OpenAPI contract
    - _Requirements: 14.11, 19.6, 19.13, 19.14_

  - [ ]* 1.2 Write tests for the HL recipients contract
    - Active-only filtering, exact three-field response, empty list case
    - Rejection for no credential, wrong credential and any Session Role
    - Regression test that pre-existing contact and standing contracts are unchanged
    - _Requirements: 14.11, 19.6, 19.13, 19.14_

- [x] 2. Candidate-service: persistence, settings and Identity client
  - [x] 2.1 Add thread and message models and the first Alembic revision
    - Add `app/models/candidate_thread.py` with `CandidateThread` (id, candidate_record_id, subject, created_by_account_id, created_by_label, created_at, last_message_at, message_count) and `CandidateThreadMessage` (id, thread_id, position, author_account_id, author_label, body, post_key, created_at)
    - Add `UNIQUE(thread_id, position)` and `UNIQUE(thread_id, author_account_id, post_key)`, an index on candidate_record_id plus last_message_at, and a check limiting labels to `HL` and `Candidate`
    - No update or delete paths are modelled; the thread anchor and subject are never updated
    - Register the models in `app/db/` and generate one revision for these two tables
    - _Requirements: 1.5, 2.3, 2.8, 2.10, 10.1, 10.7, 11.5, 11.7, 11.8, 19.1, 19.8_

  - [x] 2.2 Add notification state models and the second Alembic revision
    - Add `ThreadNotificationState` keyed by `(thread_id, recipient_account_id)` with window_started_at, window_ends_at, collected_count, updated_at, plus `ThreadNotificationPendingMessage` (state key, message_id, reported flag)
    - Add an index on `window_ends_at` for the dispatcher claim query and a cascade from thread deletion for erasure
    - Generate one separate revision for these tables
    - _Requirements: 15.5, 15.9, 15.16, 19.1, 19.8_

  - [x] 2.3 Add settings and extend the typed Identity client
    - In `app/core/config.py` add `IDENTITY_SERVICE_URL`, `IDENTITY_INTERNAL_CREDENTIAL`, `IDENTITY_REQUEST_TIMEOUT_SECONDS` (default 5), `THREAD_NOTIFICATION_WINDOW_MINUTES` (default 30, whole number 1 to 1440) and `FRONTEND_BASE_URL` (absolute URL)
    - Fail startup with an error that names the setting and never prints its value when a setting is missing, empty or invalid
    - Add typed methods to `app/clients/identity.py` for HL notification recipients and for a recipient's email and locale, using the configured timeout and mapping errors and timeouts to a dependency-unavailable error
    - Document all keys in `.env.example` with placeholders
    - _Requirements: 4.11, 14.7, 14.9, 15.7, 16.7, 16.11, 19.5, 19.9, 19.10, 19.11_

- [x] 3. Candidate-service: thread logic and APIs
  - [x] 3.1 Add Pydantic schemas and the Message_Cursor codec
    - In `app/schemas/`, add separate `ThreadAdminView` and `ThreadCandidateView` response schemas (the Candidate shape has no author account id and no HL identity), thread summary schemas, start and post request schemas (subject 1 to 200, body 1 to 5000 after trimming, Post_Key 1 to 64 after trimming, NUL rejected, no author, role, label, timestamp, position, or Candidate_Record id field accepted from a Candidate), and paged list envelopes (page size 1 to 100, default 50)
    - Add an opaque cursor encoder and decoder bound to the thread id and last position that rejects malformed or foreign cursors
    - Trim only Unicode White_Space at the ends and leave all other characters unchanged
    - _Requirements: 1.3, 1.6, 1.7, 1.11, 2.11, 2.12, 3.3, 3.4, 3.6, 4.6, 4.7, 4.8, 10.2, 10.3, 11.1, 11.3, 11.10, 20.1, 20.3, 20.7, 20.11, 20.13_

  - [x] 3.2 Implement the thread service logic
    - In `app/services/threads.py` (no FastAPI imports), implement start, post, list threads and read messages for HL_Admin and for the owning Candidate
    - Derive the anchor, author, Author_Label, timestamp and position on the server; lock the thread row to assign `message_count + 1`; create thread and first message atomically
    - Resolve a repeated Post_Key to the original Message with no new row
    - Apply the row-level rule (Candidate only reaches Threads of the Candidate_Record linked to the Session) and return one not-found shape for missing and foreign objects; evaluate the object lookup before body validation
    - Return not-found for erased records, ordering by last-Message timestamp descending with id tie-break, cursor paging with exactly-once delivery, and an empty list with the cursor unchanged when nothing is newer
    - Perform no writes on reads other than what task 4.3 adds
    - _Requirements: 1.1, 1.2, 1.3, 1.4, 1.5, 1.8, 1.9, 1.10, 2.1, 2.2, 2.3, 2.5, 2.6, 2.7, 2.8, 2.9, 2.10, 2.13, 3.1, 3.2, 3.3, 3.4, 3.5, 3.7, 3.8, 3.9, 3.10, 3.11, 4.1, 4.9, 4.10, 10.1, 10.6, 11.4, 11.7, 11.8, 11.9, 18.10, 20.8, 20.12, 20.14_

  - [x] 3.3 Add the Candidate_Thread routers
    - Add `app/api/candidate_threads.py` (HL_Admin routes addressed by Candidate_Record id) and `app/api/my_threads.py` (Candidate routes with no record id), and include both in `app/api/router.py`
    - Apply the router-level Role check as a dependency plus the service-layer rule on every route; return unauthenticated before forbidden before not-found before validation
    - Reject a Candidate calling a record-addressed route with forbidden, reject Referrer and unknown Roles with forbidden, and map Identity failures to the dependency-unavailable result in the existing error envelope
    - Reject any attempt to edit or delete a Message or change an anchor with an unsupported-operation error
    - Keep Message bodies and subjects out of error bodies, headers and logs
    - _Requirements: 1.3, 4.1, 4.2, 4.3, 4.4, 4.5, 4.11, 4.12, 4.13, 11.4, 11.6, 17.5, 20.1, 20.2, 20.4, 20.5, 20.6, 20.9, 20.10_

  - [ ]* 3.4 Write unit tests for the thread service logic
    - Start and post happy paths, validation limits and NUL rejection, Post_Key resolution, concurrent posts get distinct positions, atomic first message, ordering and paging with cursor, malformed and foreign cursors, round-trip of Arabic, Hebrew, mixed-direction and markup bodies, label immutability
    - Use a fake Identity client; no database needed for the pure parts, and mark database-backed tests to skip when `DATABASE_URL` is unset
    - _Requirements: 1.6, 1.7, 1.10, 2.3, 2.4, 2.8, 2.10, 2.11, 3.3, 3.4, 3.6, 3.11, 10.7, 11.1, 11.2, 11.3, 11.7, 11.9, 25.10_

  - [ ]* 3.5 Write the Candidate_Thread authorization matrix tests
    - One case per operation (start, post, list, read) and acting identity (HL_Admin, owning Candidate, other Candidate, Referrer, unknown Role, no Session), asserting the result category and that no Thread data is returned on rejection
    - Cases where only the router check or only the service rule passes, and identical not-found bodies for missing and foreign threads
    - _Requirements: 4.1, 4.2, 4.3, 4.4, 4.5, 4.13, 20.4, 20.5, 20.6, 20.14, 25.3_

- [x] 4. Candidate-service: timeline, candidate file and read audit
  - [x] 4.1 Add Candidate_Timeline entries for thread activity
    - Add event types `Thread_Started` and `Thread_Message_Posted` to the timeline model and add a migration revision only if the existing column is constrained
    - Write exactly one entry in the same transaction as the thread start (no `Thread_Message_Posted` for the first message) or the post, with thread id, Author_Label, actor id and the Message creation timestamp, and no body or subject
    - Roll back the whole action when the entry cannot be written; write nothing for reads, rejected requests or Post_Key resubmissions
    - Add both types to the Candidate-visible allow-list and return them to a Candidate with only type, thread id, label and timestamp, scoped to the Candidate's own record
    - _Requirements: 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.7, 12.8, 12.9, 12.10, 12.11, 19.8_

  - [x] 4.2 Add Thread summaries to the candidate file responses
    - Extend `Candidate_File_Admin` and `Candidate_File_Self` with a threads section of exactly id, subject, last-Message timestamp and message count, in the ordering of requirement 3.1, empty list when none, and no author id, body or HL identity in the Self shape
    - Return no summaries for an erased record
    - _Requirements: 5.1, 5.2, 5.9, 4.8, 17.7_

  - [x] 4.3 Audit HL reads of thread messages
    - Add `threads` to the View_Type values (add a migration revision only if the value set is constrained in the database) without changing existing values or entries
    - Append exactly one File_View_Audit_Log entry (actor id, Candidate_Record id, timestamp, nothing else) per HL_Admin response that returns one or more Messages; none for empty pages, rejected requests, posts, summaries or Candidate self-reads
    - If the entry cannot be written, return a temporary failure with no Message and no state change
    - _Requirements: 5.3, 5.4, 5.5, 5.6, 5.8, 5.9, 3.8_

  - [ ]* 4.4 Write tests for timeline, file integration and audit
    - Timeline count equals message count including after concurrent posts, no body or subject in entries, Candidate view of entries has no actor id, rollback when timeline or audit write fails, summary shapes for both file views, audit entry content and absence cases, existing View_Type values unchanged
    - _Requirements: 5.1, 5.2, 5.3, 5.4, 5.5, 5.6, 5.8, 12.1, 12.2, 12.3, 12.4, 12.5, 12.6, 12.10, 12.11_

- [x] 5. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 6. Job-service: persistence, settings and Identity client
  - [x] 6.1 Add referrer thread, message and event models with the first Alembic revision
    - Add `ReferrerThread` (anchor_type `referral_job` or `referrer_account`, nullable referral_job_id, referrer_account_id, subject, created_by_account_id, created_by_label, created_at, last_message_at, message_count), `ReferrerThreadMessage` (same constraints as the candidate side, labels `HL` and `Referrer`) and append-only `ReferrerThreadEvent` (thread_id, event_type, actor_account_id, author_label, created_at)
    - Add a check that ties `referral_job_id` to the anchor type, indexes on referrer_account_id and referral_job_id, and one revision for all three tables
    - _Requirements: 6.1, 6.3, 6.11, 6.12, 7.3, 7.7, 7.9, 10.7, 11.5, 13.1, 13.2, 19.1, 19.8_

  - [x] 6.2 Add notification state models and the second Alembic revision
    - Same shape as task 2.2 for job-service: state keyed by `(thread_id, recipient_account_id)` and a pending-message table, in a separate revision
    - _Requirements: 15.5, 15.9, 19.1, 19.8_

  - [x] 6.3 Add settings and extend the typed Identity client
    - Add the same five settings as task 2.3 with the same validation and `.env.example` entries
    - Extend `app/clients/identity.py` with HL notification recipients and the Referrer contact (email and locale only, never stored), and reuse the existing Referrer standing check
    - Map timeouts and errors to the dependency-unavailable error
    - _Requirements: 7.11, 9.11, 14.7, 14.9, 15.7, 16.7, 16.11, 19.5, 19.7, 19.9, 19.10, 19.11_

- [x] 7. Job-service: thread logic and APIs
  - [x] 7.1 Add Pydantic schemas
    - Add separate `ThreadAdminView` and `ThreadReferrerView` schemas, summaries, start and post requests with the same limits as task 3.1, an event response schema, and the shared cursor codec pattern implemented locally (no shared domain code)
    - Reject participant, recipient, visibility, author, role and label fields in request bodies with a validation error naming the field
    - The Referrer view contains no HL_Admin identity and no Candidate data
    - _Requirements: 6.10, 9.5, 9.6, 9.7, 9.9, 9.12, 10.2, 10.3, 10.4, 11.1, 11.3, 11.10, 13.3, 20.1, 20.3, 20.7, 20.11, 20.13_

  - [x] 7.2 Implement the referrer thread service logic
    - In `app/services/referrer_threads.py`, implement start (job-attached and account-attached), post, list and read for HL_Admin and for the owning Referrer
    - Check Approval_State before the job lookup for Referrer start and post, allow reads for non-Approved Referrers, reject HL_Posted_Jobs with a validation error, return one not-found shape for missing, foreign and HL-posted jobs, and accept every Job_Status
    - Reuse the locking, position, Post_Key and cursor approach of the candidate side; write `Thread_Started` or `Thread_Message_Posted` events in the same transaction and roll back on failure; write no event for reads or resubmissions
    - Never write to the Job_Status_History and never call candidate-service
    - Add an HL_Admin-only events listing, ordered by timestamp then append order and paged
    - _Requirements: 6.1, 6.2, 6.3, 6.4, 6.5, 6.6, 6.7, 6.8, 6.9, 6.11, 6.12, 6.13, 7.1, 7.2, 7.3, 7.5, 7.6, 7.7, 7.9, 7.10, 7.11, 8.1, 8.2, 8.3, 8.4, 8.6, 8.7, 8.8, 8.9, 8.10, 8.11, 9.1, 9.8, 13.1, 13.2, 13.4, 13.5, 13.7, 13.9, 13.10, 19.4_

  - [x] 7.3 Add the Referrer_Thread routers
    - Add routers for the Referrer routes (own job threads, own account threads, thread read and post) and the HL_Admin routes (referrer and job addressed, thread read and post, events), and include them in `app/api/router.py`
    - Apply the router-level Role check plus the service-layer rule; reject Candidate and unknown Roles with forbidden, Referrers addressing Candidate, Candidate_Thread or Referrer account ids with forbidden, and events requests from non-HL Roles with forbidden
    - Keep thread data out of candidate job browsing responses; return unsupported-operation for edit or delete attempts
    - _Requirements: 7.8, 7.12, 8.5, 9.1, 9.2, 9.3, 9.4, 9.8, 9.12, 9.13, 9.14, 9.15, 11.4, 11.6, 13.6, 13.8, 17.6, 20.1, 20.2, 20.4, 20.5, 20.6, 20.9, 20.10, 20.14_

  - [ ]* 7.4 Write unit tests for the referrer thread logic
    - Start and post happy paths for both anchors, Approval_State gating with read still allowed, HL_Posted_Job rejection, Post_Key resolution, concurrent ordering, event creation and rollback, events not written for reads, cursor behavior, round trip of RTL and markup text
    - _Requirements: 6.1, 6.3, 6.5, 6.9, 7.4, 7.6, 7.7, 7.9, 8.3, 8.8, 11.2, 13.1, 13.2, 13.4, 13.10, 25.10_

  - [ ]* 7.5 Write the Referrer_Thread authorization matrix tests
    - One case per operation (start, post, list, read, read events) and acting identity (HL_Admin, owning Approved Referrer, other Referrer, Candidate, unknown Role, no Session), asserting the result category, no data on rejection, no notification on rejection, and the router-only and service-only partial cases
    - _Requirements: 9.1, 9.2, 9.3, 9.4, 9.8, 9.13, 9.15, 13.6, 25.3_

- [x] 8. Durable notification batching
  - [x] 8.1 Implement candidate-service notification policy and batching
    - In `app/services/thread_notifications.py`, resolve recipients per requirement (HL author notifies the Candidate only; Candidate author notifies each Active HL_Admin; never the author; never other HL_Admins), skip erased records and inactive recipients, and finish with success for the author whatever the email outcome
    - Implement window logic on `ThreadNotificationState` with an injectable clock: Immediate_Notification and a new window when none is open, collect without email while open, Digest_Notification at window end with count and a new window, silent close when empty, concurrency-safe opening so two simultaneous messages send exactly one immediate
    - Define a `ThreadNotifier` port (Immediate, Digest) used by this logic; failed or unresolvable recipients record a terminal `Failed` state, are not retried beyond the Email_Capability bounds and are not re-reported
    - Build Idempotency_Keys from thread id, recipient id and reported message ids
    - Trigger dispatch only after the Message transaction commits, by calling this logic from the thread service post-commit
    - _Requirements: 14.1, 14.2, 14.5, 14.6, 14.8, 14.9, 14.10, 14.12, 14.13, 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.8, 15.13, 15.15, 15.17, 16.6, 16.8_

  - [x] 8.2 Add the candidate-service digest dispatcher
    - Add `app/worker/digest_dispatcher.py`, an in-process background loop started from the application lifespan in `app/main.py` and stopped on shutdown
    - Claim due windows with `SELECT ... FOR UPDATE SKIP LOCKED` (or an equivalent atomic claim) so only one instance sends each digest; process overdue windows within 60 seconds of becoming ready and each due window within 60 seconds of its end
    - Mark pending messages reported whatever the Delivery_State and open the next window
    - _Requirements: 15.3, 15.9, 15.10, 15.11, 15.12, 15.14, 15.17, 25.1_

  - [x] 8.3 Implement job-service notification policy and batching
    - Implement the same policy and window logic in `app/services/thread_notifications.py` of job-service (duplicated deliberately; no shared domain code), with recipients per requirement 14.3 and 14.4 and the Referrer contact fetched through the typed client and not stored
    - Define its own `ThreadNotifier` port and call it post-commit from the referrer thread service
    - _Requirements: 14.3, 14.4, 14.5, 14.6, 14.8, 14.9, 14.10, 14.12, 15.1, 15.2, 15.3, 15.4, 15.5, 15.6, 15.8, 15.13, 15.14, 15.15, 15.17, 16.6, 16.8, 19.7_

  - [x] 8.4 Add the job-service digest dispatcher
    - Add `app/worker/digest_dispatcher.py` with the same claim, startup-recovery and 60-second behavior as task 8.2, wired into the job-service lifespan in `app/main.py`
    - _Requirements: 15.3, 15.9, 15.10, 15.11, 15.12, 15.14, 15.17, 25.1_

  - [ ]* 8.5 Write candidate-service batching tests
    - Using a fake clock and a fake notifier: first message sends one immediate; inside-window messages collected; one digest with the right count; empty window closes silently; restart with an overdue window dispatches; repeated dispatch and two dispatcher instances send one digest; separate state per thread and recipient; invalid Window_Length (0, negative, non-integer, 1441) refuses startup naming the setting; conservation of reported plus collected equals addressed over generated message sequences
    - _Requirements: 15.1, 15.2, 15.3, 15.4, 15.5, 15.7, 15.8, 15.10, 15.12, 15.13, 15.15, 25.4_

  - [ ]* 8.6 Write job-service batching tests
    - Same cases as task 8.5 for job-service, plus HL-recipient fan-out, zero Active HL_Admins sending nothing without failing the post, and no notification for rejected requests
    - _Requirements: 14.4, 14.12, 15.1, 15.2, 15.3, 15.4, 15.5, 15.7, 15.10, 15.12, 15.13, 15.15, 25.4_

- [x] 9. Thread email templates and senders
  - [x] 9.1 Add Immediate and Digest Templates in EN, AR and HE
    - Register the thread Templates in the location the `transactional-email` capability defines for Templates, in `en`, `ar` and `he`, with right-to-left direction for `ar` and `he` and fallback to `en` for an absent or unsupported locale
    - Immediate content: Author_Label, Thread_Subject, Thread_Link, no body. Digest content: collected count of 1 or more, Thread_Subject, Thread_Link, no body and no Author_Label
    - Render the subject as literal plain text with markup and control characters neutralised
    - _Requirements: 16.2, 16.3, 16.4, 16.5, 16.10_

  - [x] 9.2 Implement the candidate-service email notifier
    - Add a `ThreadNotifier` implementation that sends through the Email_Sender_Interface only, builds the Thread_Link from `FRONTEND_BASE_URL` with the role-appropriate route, shows `HL` and never an individual admin to Candidates, and persists no subject or rendered body in the Delivery_Record
    - Wire it into the application dependencies so the local email sink receives each notification with recipient, Template, language and Delivery_State inspectable
    - _Requirements: 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.9, 16.12, 19.9, 25.1_

  - [x] 9.3 Implement the job-service email notifier
    - Same as task 9.2 for job-service, with Referrer and HL recipients and Referrer-appropriate Thread_Links
    - _Requirements: 16.1, 16.2, 16.3, 16.4, 16.5, 16.6, 16.7, 16.8, 16.9, 16.12, 19.9, 25.1_

  - [ ]* 9.4 Write template and notifier tests
    - Per-locale rendering with direction, locale fallback, no body in either email, digest count, subject with markup and control characters rendered literally, Thread_Link built from the configured base address, no internal address and no HL identity, Delivery_Record holds no subject or body, local sink inspection, invalid `FRONTEND_BASE_URL` refusing startup
    - _Requirements: 16.2, 16.3, 16.4, 16.5, 16.7, 16.9, 16.10, 16.11, 16.12_

- [x] 10. Candidate-service: erasure of thread data
  - [x] 10.1 Extend local Erasure with thread data
    - In the existing Erasure service, delete Candidate_Threads, subjects, Messages, Notification_State and pending messages for the record inside the same local transaction; retain no thread content in the Erasure_Tombstone; strip free text and Candidate account ids from the retained timeline entries
    - Make it idempotent for records with no threads and for repeated fulfil or retry; roll back everything and return a temporary failure if the thread part fails
    - Close open windows, discard collected messages and make the dispatcher skip them so nothing is sent after commit; make posts racing with Erasure either complete before it or return not-found
    - Do not call job-service
    - _Requirements: 15.16, 18.1, 18.2, 18.3, 18.4, 18.5, 18.6, 18.7, 18.8, 18.9, 18.10_

  - [ ]* 10.2 Write Erasure tests for thread data
    - Subjects, bodies and notification state removed; open windows cancelled with no email afterwards (including an overdue unsent digest); no thread content in the tombstone; repeated fulfil gives the same final state; not-found from every thread and file endpoint afterwards; job-service data untouched; rollback on injected failure
    - _Requirements: 18.1, 18.2, 18.3, 18.4, 18.6, 18.8, 18.9, 25.5_

- [x] 11. Privacy and AI-path isolation tests
  - [x] 11.1 Add candidate-service privacy, AI-path and boundary tests
    - Enumerate every outbound client and every internal-service endpoint and channel; fail when a new one is not covered; assert a unique marker in a Message body and in a Thread_Subject never appears in any `ai-matching-service` payload, model request, internal response, log record, timeline entry, audit entry, Delivery_Record, error body or tombstone
    - Assert no Admin_Note body appears in any response to a Candidate across Thread, file and timeline endpoints, and no Candidate_Thread data reaches a Referrer
    - Add the boundary test that fails on a cross-service import, another service's database reference, or an Identity call outside `app/clients/`, and a contract test of the typed Identity client against the published contracts
    - _Requirements: 4.10, 5.5, 5.7, 17.1, 17.3, 17.4, 17.5, 17.6, 17.7, 17.8, 17.9, 17.10, 17.11, 19.2, 19.3, 19.4, 19.5, 19.12, 19.15, 25.5, 25.9_

  - [x] 11.2 Add job-service privacy, AI-path and boundary tests
    - Same enumeration and marker tests as task 11.1 for job-service, plus assertions that no Candidate data or Candidate_Record id appears in any Referrer_Thread response, that candidate job browsing carries no thread data, and that Thread_Events and error bodies carry no content
    - Add the boundary test and the Identity contract test for HL recipients and Referrer contact
    - _Requirements: 9.7, 9.14, 13.3, 17.2, 17.3, 17.4, 17.5, 17.6, 17.8, 17.9, 17.11, 19.2, 19.3, 19.4, 19.5, 19.7, 19.12, 19.15, 25.9_

- [x] 12. Checkpoint - Ensure all tests pass
  - Ensure all tests pass, ask the user if questions arise.

- [x] 13. Frontend: shared thread foundation
  - [x] 13.1 Add configuration, types and the full thread i18n namespace
    - Add `VITE_THREAD_POLL_INTERVAL_SECONDS` to the frontend `.env.example` and a helper that returns whole seconds from 5 to 300, else 15
    - Add typed thread models (summary, message, cursor page, role views) under `frontend/src/lib/threads/`
    - Add the whole `threads.*` key set (Author_Labels, titles, empty, loading and error states, validation, forbidden, not-found, not-approved, scheduling prompt, admin notice, polling notice) to `en.json`, `ar.json` and `he.json` in one change, so later tasks only reference keys; any key a later task still needs is added to all three files in that task
    - _Requirements: 24.1, 24.7, 21.3, 21.7, 21.8, 21.10, 22.5, 22.8, 22.9, 23.5_

  - [x] 13.2 Build MessageItem and MessageList
    - Add `components/threads/MessageItem.tsx` and `MessageList.tsx`: localized Author_Label and timestamp in the active language direction, body and subject with `dir="auto"` so mixed scripts align by their own content, plain-text rendering with preserved line breaks and no `dangerouslySetInnerHTML`, locale-aware timestamps in the browser time zone, and optional author id shown only when the Admin view supplies it
    - Layout holds at 320 px width in RTL with no clipping
    - _Requirements: 21.2, 22.4, 23.3, 24.2, 24.3, 24.4, 24.9_

  - [x] 13.3 Build ThreadList, ThreadEmptyState, ThreadStartForm and ThreadReplyForm
    - List shows subject, last-Message time and count in the server order, with loading, empty and error-with-retry states
    - RHF + Zod forms validate trimmed subject (1 to 200) and body (1 to 5000) before any request, show localized field errors, disable send while in flight, keep the text on failure, reuse the Post_Key for an unchanged retry, and clear on success
    - An optional prop renders the Candidate-visibility notice used by HL Candidate forms
    - _Requirements: 21.1, 21.3, 21.4, 21.7, 21.11, 22.2, 22.5, 22.8, 24.1_

  - [x] 13.4 Add `useThreadPolling` and error mapping
    - Poll for messages after the last cursor one Poll_Interval after the previous request completes, append only new messages, cancel in-flight requests and stop on unmount, close, navigation or Session invalidation, keep displayed data and show the localized notice on poll failure, and retry at the next interval
    - Map 401 to sign-in redirect with Session cleared and polling stopped, 403 to the not-authorized view with the Session kept (except the not-approved Referrer case), 404 to the not-found view, and temporary and dependency failures to the retry message
    - No WebSocket or SSE
    - _Requirements: 21.5, 21.6, 21.10, 22.6, 22.9, 23.4, 23.8, 24.5, 24.6, 24.8_

  - [ ]* 13.5 Write component tests for the shared components
    - Thread list (empty, populated, order), message list with Arabic, Hebrew, English and mixed bodies and a body containing markup displayed as written, reply-form validation (empty, whitespace-only, over 5000) with no request sent, polling with fake timers including stop on close, and `dir` rtl for `ar` and `he` and ltr for `en`
    - _Requirements: 21.3, 21.5, 21.6, 24.2, 24.3, 24.9, 25.8_

- [x] 14. Frontend: Candidate threads
  - [x] 14.1 Add the candidate-service thread API client and hooks
    - Add `candidateThreadsApi.ts` (Candidate self endpoints and HL_Admin record-addressed endpoints on the single public API origin) and TanStack Query hooks in `useCandidateThreads.ts` for list, open, start, post and cursor poll, with server state only in Query
    - _Requirements: 21.1, 21.2, 21.4, 21.5, 22.1, 22.2, 22.4, 22.6_

  - [x] 14.2 Add the Candidate threads section, thread page and routes
    - Add the Threads section to the Candidate's own file page, the thread page and start form, the `threads not available yet` state when there is no record (no start form), and the scheduling prompt shown while a Scheduling_Request is `Unresolved` that only opens an empty start form
    - Add stable Candidate thread routes in `App.tsx`; show no admin control, HL identity, admin note or Referrer thread
    - _Requirements: 21.1, 21.2, 21.3, 21.8, 21.9, 21.11, 21.12, 24.10_

  - [ ]* 14.3 Write Candidate thread component tests
    - Populated and empty section, load all message pages, start and reply flows, scheduling prompt creates nothing until submit, no-record state, rejection keeps text, no HL identity displayed
    - _Requirements: 21.1, 21.2, 21.8, 21.9, 21.11, 21.12_

- [x] 15. Frontend: HL Admin Candidate threads
  - [x] 15.1 Add the Threads panel to the HL_Admin candidate file page
    - List the record's Threads, open one, show the author account id of `HL` messages from the Admin view, paged loading, start and reply with the Candidate-visibility notice, behaviors of 21.4 to 21.7, not-found handling that disables send and keeps text, and the retry message when the audited read fails
    - Render only when the Session Role is `HL_Admin`
    - _Requirements: 22.1, 22.2, 22.4, 22.5, 22.6, 22.7, 22.8, 22.9_

  - [ ]* 15.2 Write HL Candidate panel component tests
    - Visibility notice present, panel absent for other Roles, author id displayed, audit-failure and erased-record states, empty state with start action
    - _Requirements: 22.1, 22.2, 22.4, 22.5, 22.7, 22.8, 22.9_

- [x] 16. Frontend: Referrer threads
  - [x] 16.1 Add the job-service thread API client and hooks
    - Add `referrerThreadsApi.ts` (Referrer endpoints and HL_Admin job and account endpoints) and `useReferrerThreads.ts` with list, open, start, post, poll and events
    - _Requirements: 22.3, 23.1, 23.2, 23.3, 23.4_

  - [x] 16.2 Add Referrer thread sections, page and navigation
    - Add the Threads section to the Referrer's own referral job page, a Referrer threads page in the Referrer navigation for account threads, and the thread view with `HL` and `Referrer` labels and no HL identity
    - When Approval_State is not `Approved`, show existing threads and the localized notice, render no start action, reply form or send action, and keep the notice (not the not-authorized view) when the server answers forbidden; show start in the empty state only for Approved Referrers
    - Show no Candidate data or Candidate addressing control; add the routes in `App.tsx`
    - _Requirements: 23.1, 23.2, 23.3, 23.4, 23.5, 23.6, 23.7, 23.8, 24.10_

  - [ ]* 16.3 Write Referrer thread component tests
    - Approved and non-approved states, forbidden-not-approved keeps text, empty state action gating, no Candidate data, validation and polling behavior shared with the Candidate views
    - _Requirements: 23.3, 23.4, 23.5, 23.6, 23.7, 23.8_

- [x] 17. Frontend: HL Admin Referrer threads
  - [x] 17.1 Add Threads panels to the HL_Admin referral job and Referrer account views
    - List Referrer_Threads with the same fields and order, open, read with the Admin view, reply, start, and show the HL_Admin-only event listing; hide the start action on an HL_Posted_Job; do not show the Candidate-visibility notice on Referrer forms
    - _Requirements: 22.3, 22.4, 22.6, 22.7, 22.8, 22.9, 13.5_

  - [ ]* 17.2 Write HL Referrer panel component tests
    - Panel on referral job and Referrer account views, no start action on HL-posted jobs, no Candidate notice on Referrer forms, role gating
    - _Requirements: 22.3, 22.5, 22.7_

- [x] 18. Frontend: routing, localization and RTL
  - [x] 18.1 Add thread route guards and deep-link handling
    - Stable routes per role for every thread screen in `App.tsx`; a user with no Session opening a Thread_Link is sent to sign-in and returned to the addressed Thread afterwards; a signed-in Role that is not a Participant sees the not-authorized view; a missing Thread shows a not-found view that does not reveal existence
    - _Requirements: 24.5, 24.6, 24.10, 24.11, 24.12_

  - [x] 18.2 Verify i18n completeness and RTL layout
    - Add a test that every `threads.*` key exists in `en.json`, `ar.json` and `he.json`, fix any gaps in all three files, confirm English fallback instead of raw keys, and confirm `dir` and mirrored layout on every thread screen including 320 px width
    - _Requirements: 24.1, 24.2, 24.3, 24.4, 25.8, 25.11_

- [x] 19. Cross-service and end-to-end tests
  - [x] 19.1 Add the Candidate and HL end-to-end test
    - Under `backend/tests/e2e/threads/`, marked as e2e and skipped when `DATABASE_URL` or the local services are unavailable: HL_Admin starts a Thread; the local email sink holds one Immediate_Notification to the Candidate in their locale with the Thread_Link and no body; the Candidate replies; the reply appears as `Thread_Message_Posted` on the Candidate's own timeline with no actor id; the HL Admin view shows it labelled `Candidate`
    - _Requirements: 25.1, 25.6, 12.7, 16.3, 16.9_

  - [x] 19.2 Add the Referrer and HL end-to-end test
    - In the same location: an Approved Referrer starts a Thread on their own Referral_Job; the sink holds one notification per Active HL_Admin; an HL_Admin replies; the sink holds one notification to that Referrer; every Referrer_Thread operation through a Candidate Session is forbidden and returns no data
    - _Requirements: 25.1, 25.7, 9.2, 14.3, 14.4_

- [x] 20. Final checkpoint - Ensure all tests pass
  - Run lint, format check, type check and tests for identity-service, candidate-service, job-service and the frontend, apply every migration alone to an empty database in each service, and ask the user if questions arise.

## Notes

- Tasks marked with `*` are optional and can be skipped for a faster MVP. The privacy, AI-path and service-boundary tests (11.1, 11.2) are not optional because requirement 17.9 and 19.15 mandate them and they guard the PRD invariants.
- Each task cites granular requirement clauses for traceability.
- Schema changes: candidate-service revisions come from tasks 2.1, 2.2 and, only if constrained, 4.1 and 4.3. Job-service revisions come from tasks 6.1 and 6.2.
- Batching policy is implemented separately in each service on purpose (assumption A1); nothing thread-related goes to `backend/shared/`.
- Open questions in `requirements.md` do not block these tasks; the assumptions A1 to A12 apply.

## Task Dependency Graph

```json
{
  "waves": [
    { "id": 0, "tasks": ["1.1", "2.1", "6.1", "13.1"] },
    { "id": 1, "tasks": ["1.2", "2.2", "2.3", "3.1", "6.2", "6.3", "7.1", "9.1", "13.2", "13.3", "13.4"] },
    { "id": 2, "tasks": ["3.2", "4.2", "7.2", "13.5", "14.1", "16.1"] },
    { "id": 3, "tasks": ["3.3", "4.1", "7.3", "8.3", "14.2"] },
    { "id": 4, "tasks": ["4.3", "8.4", "14.3", "15.1"] },
    { "id": 5, "tasks": ["8.1", "9.3", "15.2", "16.2"] },
    { "id": 6, "tasks": ["3.4", "3.5", "4.4", "7.4", "7.5", "8.2", "8.6", "10.1", "11.2", "16.3", "17.1"] },
    { "id": 7, "tasks": ["8.5", "9.2", "10.2", "17.2", "18.1"] },
    { "id": 8, "tasks": ["9.4", "11.1", "18.2"] },
    { "id": 9, "tasks": ["19.1", "19.2"] }
  ]
}
```
