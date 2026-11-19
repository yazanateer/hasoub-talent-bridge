# Implementation Plan

**Status:** approved (2026-11-19)

---

## 1. Identity Service contracts

- [ ] 1.1 Review the existing Identity Service internal-client/authentication conventions.
- [ ] 1.2 Add the internal contract for resolving Active `HL_Admin` notification recipients.
- [ ] 1.3 Return only:
  - Account_Identifier
  - email
  - Recipient_Locale
- [ ] 1.4 Reuse existing Candidate/Referrer contact contracts where possible.
- [ ] 1.5 Protect all internal endpoints with the existing internal-caller authentication mechanism.
- [ ] 1.6 Add/update typed clients in `candidate-service` and `job-service`.
- [ ] 1.7 Add contract/API tests for success, unauthorized access, unavailable Identity Service, and empty HL recipient lists.

---

## 2. Candidate Thread database models

- [ ] 2.1 Add `CandidateThread`.
- [ ] 2.2 Add `CandidateThreadMessage`.
- [ ] 2.3 Add Candidate Thread notification-state persistence.
- [ ] 2.4 Add any normalized pending-notification-message table required by the design.
- [ ] 2.5 Add constraints/indexes for:
  - Candidate Record lookup
  - last-message ordering
  - `(thread_id, position)`
  - `(thread_id, author_account_id, post_key)` idempotency
  - due notification windows
- [ ] 2.6 Add the Candidate Service Alembic migration.
- [ ] 2.7 Ensure the Candidate Service migration succeeds independently.

---

## 3. Candidate Thread schemas and errors

- [ ] 3.1 Add create-thread request schemas.
- [ ] 3.2 Add create-message request schemas with `Post_Key`.
- [ ] 3.3 Add Thread summary schemas.
- [ ] 3.4 Add paginated/cursor-based Message response schemas.
- [ ] 3.5 Add separate:
  - `ThreadAdminView`
  - `ThreadCandidateView`
- [ ] 3.6 Add validation for Thread Subject, Message body, Post_Key and page size.
- [ ] 3.7 Reuse the existing API error-envelope conventions.

---

## 4. Candidate Thread service logic

- [ ] 4.1 Implement Candidate Thread creation.
- [ ] 4.2 Derive Candidate Record from the Candidate Session.
- [ ] 4.3 Implement HL Admin creation by Candidate Record identifier.
- [ ] 4.4 Create Thread + first Message atomically.
- [ ] 4.5 Implement Message posting.
- [ ] 4.6 Implement server-derived:
  - author Account_Identifier
  - Author_Label
  - timestamp
  - position
- [ ] 4.7 Implement `Post_Key` idempotency.
- [ ] 4.8 Implement concurrent-safe Message ordering using transaction/row locking.
- [ ] 4.9 Implement Thread listing ordered by latest Message.
- [ ] 4.10 Implement Message pagination/cursor retrieval.
- [ ] 4.11 Implement Candidate ownership checks.
- [ ] 4.12 Ensure cross-candidate access returns the same not-found response as a missing Thread.

---

## 5. Candidate Thread API

- [ ] 5.1 Add Candidate self-service Thread routes.
- [ ] 5.2 Add HL Admin Candidate Thread routes.
- [ ] 5.3 Register the routes with the Candidate Service router.
- [ ] 5.4 Add router-level RBAC.
- [ ] 5.5 Keep service-level ownership checks in the service layer.
- [ ] 5.6 Publish all endpoints and schemas in OpenAPI.
- [ ] 5.7 Ensure a `Referrer` cannot access Candidate Thread endpoints.

---

## 6. Candidate Timeline integration

- [ ] 6.1 Add `Thread_Started` timeline event support.
- [ ] 6.2 Add `Thread_Message_Posted` timeline event support.
- [ ] 6.3 Create the first Timeline event atomically with Thread creation.
- [ ] 6.4 Create later Timeline events atomically with Message posting.
- [ ] 6.5 Add Thread events to the Candidate-visible allow-list.
- [ ] 6.6 Hide actor Account_Identifier from Candidate-facing Timeline responses.
- [ ] 6.7 Ensure Timeline entries never contain Message body or Thread Subject.

---

## 7. Candidate File and audit integration

- [ ] 7.1 Add Candidate Thread summaries to `Candidate_File_Admin`.
- [ ] 7.2 Add permitted Candidate Thread summaries to `Candidate_File_Self`.
- [ ] 7.3 Add `threads` to the existing file-view audit type.
- [ ] 7.4 Record exactly one audit entry when an HL Admin successfully reads one or more Candidate Thread Messages.
- [ ] 7.5 Do not audit:
  - Candidate self-reads
  - Thread summary reads
  - empty Message responses
  - rejected requests
  - Message creation
- [ ] 7.6 Ensure audit entries contain no Thread Subject, Message body, or Thread identifier.

---

## 8. Job Service Referrer Thread models

- [ ] 8.1 Add `ReferrerThread`.
- [ ] 8.2 Add `ReferrerThreadMessage`.
- [ ] 8.3 Add `ReferrerThreadEvent`.
- [ ] 8.4 Add Referrer Thread notification-state persistence.
- [ ] 8.5 Add any normalized pending-notification-message table required.
- [ ] 8.6 Support anchors:
  - Referral Job
  - Referrer Account
- [ ] 8.7 Add indexes/constraints equivalent to Candidate Threads.
- [ ] 8.8 Add the Job Service Alembic migration.
- [ ] 8.9 Ensure Job Service migrations run independently.

---

## 9. Referrer Thread schemas and service logic

- [ ] 9.1 Add Referrer Thread request/response schemas.
- [ ] 9.2 Add separate:
  - `ThreadAdminView`
  - `ThreadReferrerView`
- [ ] 9.3 Implement Referral Job-attached Thread creation.
- [ ] 9.4 Implement Referrer Account-attached Thread creation.
- [ ] 9.5 Reject HL-posted Jobs as Referrer Thread anchors.
- [ ] 9.6 Enforce Referrer ownership using `posted_by`.
- [ ] 9.7 Enforce Referrer approval rules:
  - Approved may start/post
  - non-approved may only read existing permitted Threads
- [ ] 9.8 Implement Message posting, ordering, pagination, and `Post_Key` idempotency.
- [ ] 9.9 Prevent cross-referrer Thread access.
- [ ] 9.10 Ensure Candidate Sessions cannot access Referrer Threads.

---

## 10. Referrer Thread API and events

- [ ] 10.1 Add Referrer self-service Thread routes.
- [ ] 10.2 Add HL Admin Referrer Account Thread routes.
- [ ] 10.3 Add HL Admin Referral Job Thread routes.
- [ ] 10.4 Add HL Admin Thread Event route.
- [ ] 10.5 Register Job Service routes.
- [ ] 10.6 Add router-level RBAC.
- [ ] 10.7 Create `Thread_Started` event atomically with Thread creation.
- [ ] 10.8 Create `Thread_Message_Posted` event atomically with Message posting.
- [ ] 10.9 Keep Thread Events append-only and HL-only.
- [ ] 10.10 Ensure Thread Events contain no Message body or Thread Subject.

---

## 11. Notification batching infrastructure

Implement independently in Candidate Service and Job Service while reusing shared technical helpers only where appropriate.

- [ ] 11.1 Add configuration for notification-window length with default `30` minutes.
- [ ] 11.2 Add an injectable clock for batching logic.
- [ ] 11.3 Implement per-Thread/per-recipient Notification State.
- [ ] 11.4 First Message after a quiet period sends an Immediate Notification.
- [ ] 11.5 Additional Messages during an open window are collected.
- [ ] 11.6 At window expiry, send exactly one Digest Notification when pending Messages exist.
- [ ] 11.7 Close an empty expired window without sending email.
- [ ] 11.8 Persist window state across service restarts.
- [ ] 11.9 Process overdue windows after service startup.
- [ ] 11.10 Add background due-window dispatch.
- [ ] 11.11 Prevent duplicate Digest dispatch across concurrent service instances.
- [ ] 11.12 Ensure simultaneous first Messages produce only one Immediate Notification.
- [ ] 11.13 Keep Candidate Service and Job Service notification state independent.

---

## 12. Thread notification recipients

- [ ] 12.1 Candidate Thread written by HL → notify Candidate.
- [ ] 12.2 Candidate Thread written by Candidate → notify Active HL Admins.
- [ ] 12.3 Referrer Thread written by HL → notify owning Referrer.
- [ ] 12.4 Referrer Thread written by Referrer → notify Active HL Admins.
- [ ] 12.5 Never notify the Message author.
- [ ] 12.6 Do not notify other HL Admins about an HL-authored Message.
- [ ] 12.7 Handle missing/unavailable recipient contact data without rolling back the committed Message.
- [ ] 12.8 Record delivery failures through the existing transactional-email delivery-state mechanism.

---

## 13. Email templates and links

- [ ] 13.1 Add Immediate Thread notification templates in EN/AR/HE.
- [ ] 13.2 Add Digest Thread notification templates in EN/AR/HE.
- [ ] 13.3 Immediate email contains:
  - Author_Label
  - Thread_Subject
  - Thread_Link
- [ ] 13.4 Digest email contains:
  - collected Message count
  - Thread_Subject
  - Thread_Link
- [ ] 13.5 Never include Message bodies in thread emails.
- [ ] 13.6 Never expose an individual HL Admin identity to Candidate/Referrer recipients.
- [ ] 13.7 Build Thread links using configured `FRONTEND_BASE_URL`.
- [ ] 13.8 Add/update `.env.example` configuration.

---

## 14. Candidate erasure integration

- [ ] 14.1 Add Candidate Thread deletion to the existing local Candidate erasure transaction.
- [ ] 14.2 Remove Candidate Threads.
- [ ] 14.3 Remove Candidate Thread Messages.
- [ ] 14.4 Remove Candidate Thread Notification State.
- [ ] 14.5 Remove pending Digest state.
- [ ] 14.6 Ensure no notification is sent after Candidate erasure completes.
- [ ] 14.7 Keep erasure idempotent.
- [ ] 14.8 Ensure the Erasure Tombstone contains no Thread Subject, Message body, or author personal information.
- [ ] 14.9 Do not call Job Service during Candidate erasure.

---

## 15. Privacy and AI-path protection

- [ ] 15.1 Review all Candidate Service outbound clients.
- [ ] 15.2 Review all Job Service outbound clients.
- [ ] 15.3 Ensure Thread Subject and Message body are never sent to:
  - `ai-matching-service`
  - model clients
  - embeddings
  - retrieval/vector/search indexes
  - application-service internal contracts
- [ ] 15.4 Ensure Thread content is not written to logs, metrics, audit records, Timeline free text, Thread Events, or Delivery Records.
- [ ] 15.5 Add marker-based tests proving Thread content does not enter AI/internal paths.
- [ ] 15.6 Ensure Candidate responses never expose Admin Notes or internal Candidate content.
- [ ] 15.7 Ensure Referrer responses contain no Candidate data.

---

## 16. Shared frontend Thread components

- [ ] 16.1 Add reusable Thread list component.
- [ ] 16.2 Add Thread view component.
- [ ] 16.3 Add Message list/item components.
- [ ] 16.4 Add new-Thread form.
- [ ] 16.5 Add reply form.
- [ ] 16.6 Add loading, empty, error, forbidden, and not-found states.
- [ ] 16.7 Render Message bodies as plain text.
- [ ] 16.8 Preserve line breaks.
- [ ] 16.9 Support mixed-direction Message content.
- [ ] 16.10 Do not use `dangerouslySetInnerHTML`.

---

## 17. Frontend API clients and polling

- [ ] 17.1 Add Candidate Thread API client/hooks.
- [ ] 17.2 Add Referrer Thread API client/hooks.
- [ ] 17.3 Add cursor-based Message polling.
- [ ] 17.4 Read poll interval from `VITE_THREAD_POLL_INTERVAL_SECONDS`.
- [ ] 17.5 Default invalid/missing value to 15 seconds.
- [ ] 17.6 Stop/cancel polling on navigation, unmount, or invalid Session.
- [ ] 17.7 Reuse `Post_Key` after a failed resend of unchanged Message text.
- [ ] 17.8 Prevent duplicate sends while a request is in flight.

---

## 18. Candidate frontend

- [ ] 18.1 Add Threads section to Candidate File.
- [ ] 18.2 Show Thread list summaries.
- [ ] 18.3 Add Candidate new-Thread flow.
- [ ] 18.4 Add Candidate Thread detail/message view.
- [ ] 18.5 Add Candidate reply flow.
- [ ] 18.6 Add unresolved scheduling prompt that opens the new-Thread form.
- [ ] 18.7 Never expose individual HL identity or admin-only controls.
- [ ] 18.8 Handle Candidate with no Candidate Record.

---

## 19. HL Admin frontend

- [ ] 19.1 Add Candidate Thread panel to Admin Candidate File.
- [ ] 19.2 Add Admin new-Candidate-Thread flow.
- [ ] 19.3 Add Candidate Thread read/reply view.
- [ ] 19.4 Display Candidate-visible warning beside Candidate Thread forms.
- [ ] 19.5 Add Referrer Thread panel to admin Referral Job view.
- [ ] 19.6 Add Referrer Thread panel to admin Referrer Account view.
- [ ] 19.7 Add admin Referrer Thread read/reply flow.
- [ ] 19.8 Do not offer Referrer Thread creation for HL-posted Jobs.
- [ ] 19.9 Display author Account_Identifier only in Admin views.

---

## 20. Referrer frontend

- [ ] 20.1 Add Thread section to Referrer's Referral Job page.
- [ ] 20.2 Add Referrer account-level Threads page.
- [ ] 20.3 Add new Referrer Thread flow.
- [ ] 20.4 Add Referrer Thread read/reply flow.
- [ ] 20.5 For non-approved Referrers:
  - allow permitted reads
  - hide start/reply actions
  - show localized approval message
- [ ] 20.6 Ensure no Candidate data or Candidate navigation is exposed.

---

## 21. Localization and RTL

- [ ] 21.1 Add all Threads strings to `en.json`.
- [ ] 21.2 Add equivalent Arabic strings to `ar.json`.
- [ ] 21.3 Add equivalent Hebrew strings to `he.json`.
- [ ] 21.4 Ensure Author Labels are localized.
- [ ] 21.5 Ensure error/validation/loading/empty states are localized.
- [ ] 21.6 Verify RTL for Arabic and Hebrew.
- [ ] 21.7 Verify LTR for English.
- [ ] 21.8 Verify mixed Arabic/Hebrew/English Message rendering.
- [ ] 21.9 Verify layout at 320px viewport width.

---

## 22. Candidate Service automated tests

- [ ] 22.1 Test Thread creation by Candidate and HL Admin.
- [ ] 22.2 Test invalid subject/body/Post_Key.
- [ ] 22.3 Test message ordering.
- [ ] 22.4 Test concurrent posting.
- [ ] 22.5 Test Post_Key idempotency.
- [ ] 22.6 Test pagination/cursors.
- [ ] 22.7 Test complete authorization matrix.
- [ ] 22.8 Test cross-candidate isolation.
- [ ] 22.9 Test Candidate File summaries.
- [ ] 22.10 Test file-view audit behavior.
- [ ] 22.11 Test Timeline integration.
- [ ] 22.12 Test Candidate erasure.
- [ ] 22.13 Test privacy/AI exclusion.
- [ ] 22.14 Test Immediate/Digest batching using the injectable clock.
- [ ] 22.15 Test restart recovery and duplicate-dispatch prevention.

---

## 23. Job Service automated tests

- [ ] 23.1 Test Referral Job-attached Thread creation.
- [ ] 23.2 Test Referrer Account-attached Thread creation.
- [ ] 23.3 Test HL-posted Job rejection.
- [ ] 23.4 Test Approved vs non-approved Referrer behavior.
- [ ] 23.5 Test cross-referrer isolation.
- [ ] 23.6 Test Candidate rejection.
- [ ] 23.7 Test Message ordering/concurrency.
- [ ] 23.8 Test Post_Key idempotency.
- [ ] 23.9 Test pagination/cursors.
- [ ] 23.10 Test Thread Events.
- [ ] 23.11 Test Identity Service failure behavior.
- [ ] 23.12 Test privacy/AI exclusion.
- [ ] 23.13 Test Immediate/Digest batching.
- [ ] 23.14 Test restart recovery and duplicate-dispatch prevention.

---

## 24. Frontend tests

- [ ] 24.1 Test empty and populated Thread lists.
- [ ] 24.2 Test Thread ordering.
- [ ] 24.3 Test Message ordering.
- [ ] 24.4 Test start/reply validation.
- [ ] 24.5 Test in-flight send protection.
- [ ] 24.6 Test Post_Key retry behavior.
- [ ] 24.7 Test polling with fake timers.
- [ ] 24.8 Test polling cancellation.
- [ ] 24.9 Test loading/error/forbidden/not-found states.
- [ ] 24.10 Test non-approved Referrer read-only state.
- [ ] 24.11 Test EN/AR/HE strings.
- [ ] 24.12 Test RTL/LTR behavior.
- [ ] 24.13 Test mixed-direction Message text.
- [ ] 24.14 Test markup is rendered literally and not executed.

---

## 25. Local integration and E2E tests

- [ ] 25.1 Start the required local Docker Compose services.
- [ ] 25.2 Apply Identity, Candidate, and Job Service migrations.
- [ ] 25.3 Verify the local email sink.

### Candidate flow

- [ ] 25.4 HL Admin starts a Candidate Thread.
- [ ] 25.5 Candidate receives one Immediate Notification.
- [ ] 25.6 Verify email locale, Thread Link, and absence of Message body.
- [ ] 25.7 Candidate replies.
- [ ] 25.8 Verify `Thread_Message_Posted` appears in Candidate Timeline.
- [ ] 25.9 Verify HL sees the reply labelled `Candidate`.

### Referrer flow

- [ ] 25.10 Approved Referrer starts a Thread on their Referral Job.
- [ ] 25.11 Verify Active HL Admins receive notification.
- [ ] 25.12 HL Admin replies.
- [ ] 25.13 Verify Referrer receives notification.
- [ ] 25.14 Verify Candidate Session is forbidden from all Referrer Thread operations.

---

## 26. Final validation

- [ ] 26.1 Run Candidate Service migrations from an empty database.
- [ ] 26.2 Run Job Service migrations from an empty database.
- [ ] 26.3 Run Identity Service tests.
- [ ] 26.4 Run Candidate Service tests.
- [ ] 26.5 Run Job Service tests.
- [ ] 26.6 Run frontend tests.
- [ ] 26.7 Run backend lint/format/type checks.
- [ ] 26.8 Run frontend lint/type checks.
- [ ] 26.9 Run frontend production build.
- [ ] 26.10 Run pre-commit checks.
- [ ] 26.11 Search the final diff for:
  - unresolved TODOs
  - conflict markers
  - accidental debug logging
  - Thread content in logs
  - missing translations
  - unrelated changes
- [ ] 26.12 Verify no AWS resources or AWS-only dependencies were introduced.
- [ ] 26.13 Verify no sixth microservice was introduced.
- [ ] 26.14 Verify Candidate Service and Job Service remain independently buildable/migratable/testable.
- [ ] 26.15 Verify all approved requirements are covered by implementation or automated tests.

---

## 27. Complete the spec

- [ ] 27.1 Mark all completed tasks in this file.
- [ ] 27.2 Update roadmap/spec status according to the existing project workflow.
- [ ] 27.3 Review `requirements.md`, `design.md`, and implementation for consistency.
- [ ] 27.4 Commit the complete Threads implementation with a clear commit message.
