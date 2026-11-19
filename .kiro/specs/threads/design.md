# Design Document

**Status:** approved (2026-11-19)

---

## 1. Overview

The Threads feature adds object-attached conversations to Hasoub Talent Bridge.

Version 1 supports two thread types:

- Candidate ↔ HL threads attached to a Candidate Record
- Referrer ↔ HL threads attached to a Referral Job or Referrer Account

There is no standalone inbox and no new microservice.

Ownership follows the existing domain boundaries:

- `candidate-service` owns Candidate Threads
- `job-service` owns Referrer Threads
- `identity-service` remains the source of truth for accounts, roles, email addresses, preferred languages, and referrer standing
- the existing transactional-email capability is reused for email delivery

Thread content is communication data only. It must never be sent to AI matching, embeddings, retrieval, model prompts, or any other AI path.

The feature remains local-first and must run without AWS.

---

## 2. Architecture

```text
                         Frontend
                            |
            +---------------+---------------+
            |                               |
            v                               v
     candidate-service                job-service
            |                               |
     Candidate Threads                Referrer Threads
     Messages                         Messages
     Candidate Timeline               Thread Events
     Notification State               Notification State
            |                               |
            +---------------+---------------+
                            |
                            v
                     identity-service
               accounts / roles / email /
              locale / referrer standing /
                 active HL recipients

candidate-service and job-service
            |
            v
   transactional-email capability
            |
            v
      Local Email Sink
```

`candidate-service` and `job-service` do not call each other for thread operations.

Each service communicates with `identity-service` only through typed clients under its existing `app/clients/` convention.

---

## 3. Service Responsibilities

### 3.1 Candidate Service

Owns:

- Candidate Thread persistence
- Candidate Thread Messages
- message ordering and idempotency
- Candidate Timeline integration
- Candidate File thread summaries
- thread read auditing
- Candidate Thread notification state
- Candidate Thread erasure
- Candidate Thread APIs

### 3.2 Job Service

Owns:

- Referrer Thread persistence
- Referrer Thread Messages
- message ordering and idempotency
- Referrer Thread Events
- Referrer Thread notification state
- Referral Job and Referrer Account thread APIs

### 3.3 Identity Service

Provides existing or additive internal contracts for:

- authenticated account identity
- role
- email address
- recipient locale
- referrer approval state
- Active HL Admin notification recipients

Identity data is not duplicated into thread storage except stable account identifiers required for authorship/audit.

### 3.4 Frontend

Provides role-specific thread experiences for:

- Candidate
- HL Admin
- Referrer

Updates use polling rather than WebSockets or server push.

---

## 4. Data Model

The two owning services use equivalent concepts but maintain independent tables and migrations.

### 4.1 Candidate Thread

Suggested model:

```text
CandidateThread
---------------
id
candidate_record_id
subject
created_by_account_id
created_by_label
created_at
last_message_at
message_count
```

A Candidate Record may contain multiple threads.

The thread anchor and subject are immutable after creation.

### 4.2 Candidate Thread Message

```text
CandidateThreadMessage
----------------------
id
thread_id
position
author_account_id
author_label
body
post_key
created_at
```

Important constraints:

```text
UNIQUE(thread_id, position)

UNIQUE(
    thread_id,
    author_account_id,
    post_key
)
```

`author_label` is derived server-side from the authenticated role.

Allowed labels:

```text
HL
Candidate
```

---

### 4.3 Referrer Thread

Suggested model:

```text
ReferrerThread
--------------
id
anchor_type
referral_job_id nullable
referrer_account_id
subject
created_by_account_id
created_by_label
created_at
last_message_at
message_count
```

`anchor_type` is:

```text
referral_job
referrer_account
```

For a job-attached thread:

```text
referral_job_id = job.id
referrer_account_id = job.posted_by
```

For an account-attached thread:

```text
referral_job_id = null
referrer_account_id = owning Referrer
```

---

### 4.4 Referrer Thread Message

```text
ReferrerThreadMessage
---------------------
id
thread_id
position
author_account_id
author_label
body
post_key
created_at
```

Allowed labels:

```text
HL
Referrer
```

The same ordering and idempotency approach used for Candidate messages should be reused.

---

### 4.5 Referrer Thread Event

```text
ReferrerThreadEvent
-------------------
id
thread_id
event_type
actor_account_id
author_label
created_at
```

Supported event types:

```text
Thread_Started
Thread_Message_Posted
```

Thread Events contain no message body or subject.

---

## 5. Message Creation and Ordering

Messages are immutable.

The server assigns:

- author
- author label
- timestamp
- message position

The client cannot control these values.

Messages are ordered by `position`, not solely by timestamp.

To safely support concurrent posts, message creation should lock the owning Thread row inside the transaction.

Conceptually:

```text
BEGIN

authorize actor
check Post_Key

lock Thread

next_position = message_count + 1

insert Message

update:
    message_count
    last_message_at

append timeline/event

COMMIT
```

This prevents lost posts and duplicate positions.

---

## 6. Post Idempotency

Every post carries a client-generated `Post_Key`.

Uniqueness is scoped to:

```text
Thread
+ Author
+ Post_Key
```

If a request is retried with the same `Post_Key`, the existing Message is returned instead of creating another one.

The retry must not create another:

- Message
- Timeline entry
- Thread Event
- notification trigger

---

## 7. Authorization

Every thread operation uses two authorization layers.

### Router level

Verify that the authenticated role is permitted for the endpoint.

Candidate Thread endpoints:

```text
Candidate
HL_Admin
```

Referrer Thread endpoints:

```text
Referrer
HL_Admin
```

### Service level

Verify ownership of the requested resource.

Candidate example:

```text
Session Candidate
        |
        v
linked Candidate_Record
        |
        v
Thread.candidate_record_id
```

Referrer example:

```text
Session Referrer
        |
        v
Thread.referrer_account_id
```

Both checks are required.

Frontend visibility is not considered a security mechanism.

---

## 8. Resource Privacy

For Candidate and Referrer callers:

```text
resource does not exist
```

and:

```text
resource exists but belongs to another account
```

must produce the same not-found response.

This prevents resource enumeration.

Candidates must never receive:

- Referrer Thread data
- individual HL Admin identity
- admin notes
- one-on-one internal write-ups

Referrers must never receive:

- Candidate Thread data
- Candidate profile data
- CV information
- application details
- individual HL Admin identity

---

## 9. API Structure

Exact paths should follow existing repository conventions.

### 9.1 Candidate Self

Logical operations:

```text
POST  own thread
GET   own threads
GET   own thread/messages
POST  own thread message
```

The Candidate Record is derived from the authenticated Session.

Candidates do not submit a Candidate Record identifier.

---

### 9.2 HL Admin — Candidate

Logical operations:

```text
POST  candidate/{id}/threads
GET   candidate/{id}/threads
GET   candidate/{id}/threads/{thread_id}
POST  candidate/{id}/threads/{thread_id}/messages
```

---

### 9.3 Referrer

Logical operations:

```text
POST  account thread
GET   own threads

POST  own referral-job/{job_id}/threads
GET   own referral-job/{job_id}/threads

GET   thread/{thread_id}
POST  thread/{thread_id}/messages
```

Only Approved Referrers may start or post.

Non-approved Referrers may read existing permitted threads as defined in the requirements.

---

### 9.4 HL Admin — Referrer

Logical operations:

```text
POST  referrer/{id}/threads
GET   referrer/{id}/threads

POST  referral-job/{job_id}/threads
GET   referral-job/{job_id}/threads

GET   referrer-thread/{thread_id}
POST  referrer-thread/{thread_id}/messages

GET   referrer-thread/{thread_id}/events
```

An HL-posted job cannot have a Referrer Thread.

---

## 10. Role-Specific Response Schemas

Do not expose one universal response and remove fields dynamically.

Use separate schemas:

```text
ThreadAdminView
ThreadCandidateView
ThreadReferrerView
```

### Admin view

May include:

- author account identifier
- author label
- message body
- timestamps
- thread metadata

### Candidate / Referrer views

Expose:

- author label
- body
- timestamp
- position

Do not expose an individual HL Admin's identity.

---

## 11. Pagination and Polling

Message retrieval uses an opaque cursor based on message ordering.

Conceptually the cursor represents:

```text
thread_id
+
last_message_position
```

The server validates that the cursor belongs to the requested Thread.

The frontend polls for messages after the latest known cursor.

Default polling interval:

```text
15 seconds
```

Frontend configuration:

```text
VITE_THREAD_POLL_INTERVAL_SECONDS
```

Polling stops when:

- the user leaves the Thread
- the component unmounts
- the Session becomes invalid
- the Thread view closes

No WebSocket or SSE infrastructure is introduced.

---

## 12. Candidate Timeline Integration

Candidate Thread activity creates existing Candidate Timeline entries.

Types:

```text
Thread_Started
Thread_Message_Posted
```

A timeline entry contains only the metadata required by the requirements:

- Thread identifier
- Author Label
- actor identifier where allowed
- timestamp

It contains no:

- Message body
- Thread subject

Thread and first Message creation plus `Thread_Started` must be atomic.

Message creation plus `Thread_Message_Posted` must also be atomic.

---

## 13. Referrer Thread Events

Job Service maintains its own append-only activity log.

Thread creation produces:

```text
Thread_Started
```

A later message produces:

```text
Thread_Message_Posted
```

Thread Events are visible to HL Admin only.

They are not written to:

- Candidate Timeline
- Job Status History

---

## 14. Candidate File Integration

Candidate File responses include Thread summaries only.

Suggested summary:

```text
id
subject
last_message_at
message_count
```

Message bodies are retrieved separately through Thread endpoints.

Both:

```text
Candidate_File_Admin
Candidate_File_Self
```

receive their permitted Thread summaries.

---

## 15. Candidate File Read Audit

When an HL Admin successfully reads one or more Candidate Thread Messages, Candidate Service creates one:

```text
File_View_Audit_Log
```

entry with:

```text
View_Type = threads
```

The entry contains:

- actor identifier
- Candidate Record identifier
- timestamp

It does not contain:

- Thread subject
- Message body
- Thread identifier

Candidate self-reads are not audit logged.

---

## 16. Notification Architecture

The existing transactional-email capability remains responsible for email transport.

Candidate Service and Job Service remain responsible for:

- deciding recipients
- maintaining batching state
- deciding Immediate vs Digest notification
- creating the Thread link

Each service maintains its own notification state.

---

## 17. Notification State

Suggested model:

```text
ThreadNotificationState
-----------------------
thread_id
recipient_account_id
window_started_at
window_ends_at
collected_count
updated_at
```

If required, collected Messages can use a normalized child table:

```text
ThreadNotificationPendingMessage
--------------------------------
notification_state_id
message_id
```

Unique logical key:

```text
thread_id
+
recipient_account_id
```

State is persisted so notification windows survive service restarts.

---

## 18. Immediate and Digest Notifications

For each Thread and recipient:

```text
new Message committed
        |
        v
open Notification Window?
```

If no:

```text
send Immediate Notification
        |
        v
open 30-minute window
```

If yes:

```text
record Message as pending
        |
        v
send no email now
```

When the window expires:

```text
pending Messages?
```

If yes:

```text
send one Digest Notification
        |
        v
mark pending Messages reported
        |
        v
open next window
```

If no:

```text
close the window
```

The next Message after a quiet period becomes Immediate again.

---

## 19. Digest Dispatcher

Each owning service runs a lightweight background dispatcher.

It:

1. finds Notification Windows whose end time has passed;
2. claims the state transactionally;
3. sends the required Digest;
4. updates the durable Notification State.

The implementation must prevent two service instances from sending the same Digest.

A database locking mechanism such as:

```text
SELECT ... FOR UPDATE SKIP LOCKED
```

or an equivalent atomic claim may be used.

On startup, overdue windows are processed automatically.

---

## 20. Notification Recipients

### Candidate Thread

HL writes:

```text
Candidate receives notification
```

Candidate writes:

```text
Active HL Admins receive notification
```

### Referrer Thread

HL writes:

```text
owning Referrer receives notification
```

Referrer writes:

```text
Active HL Admins receive notification
```

The author is never notified about their own Message.

An HL Admin Message does not notify other HL Admins.

---

## 21. Identity Service Contracts

The feature adds or reuses typed internal contracts.

A new additive Identity contract may expose Active HL notification recipients.

Minimal response:

```json
{
  "account_id": "...",
  "email": "...",
  "locale": "en"
}
```

Only Active HL Admins are returned.

Existing contact contracts should be reused for Candidate and Referrer notification recipients where possible.

No service may query Identity Service's database directly.

---

## 22. Email Templates

Add Immediate and Digest thread templates in:

```text
en
ar
he
```

Immediate notification includes:

- Author Label
- Thread Subject
- Thread Link

Digest includes:

- number of collected Messages
- Thread Subject
- Thread Link

Neither includes Message bodies.

Candidate and Referrer recipients see `HL`, not an individual administrator identity.

---

## 23. Thread Links

Links are built from a configured frontend base URL.

Example configuration:

```text
FRONTEND_BASE_URL
```

The link points to the role-appropriate Thread route.

Backend/internal service addresses must never appear in notifications.

---

## 24. Privacy and AI Isolation

Thread content must never enter:

- `ai-matching-service`
- model-client requests
- embeddings
- vector indexes
- RAG indexes
- AI search inputs
- application-service internal contracts
- logs
- metrics
- audit records
- Timeline free text
- Thread Events
- persisted Delivery Records

The only allowed external rendering of a Thread Subject is the recipient email defined by the requirements.

Message bodies are not included in email.

Automated tests must verify this invariant using unique marker strings.

---

## 25. Candidate Erasure

Candidate erasure includes:

- Candidate Threads
- Thread Subjects
- Candidate Thread Messages
- Candidate Thread Notification State
- pending Digest state

The deletion occurs within the existing Candidate local erasure transaction.

After erasure, Candidate Thread endpoints return not found.

Candidate Service does not call Job Service during erasure.

Referrer Threads remain unchanged.

---

## 26. Frontend Structure

Shared presentation components should be reused where practical.

Suggested structure:

```text
frontend/src/components/threads/
    ThreadList.tsx
    ThreadView.tsx
    MessageList.tsx
    MessageItem.tsx
    ThreadStartForm.tsx
    ThreadReplyForm.tsx
    ThreadEmptyState.tsx
```

Domain-specific API/hooks remain separate:

```text
frontend/src/lib/threads/
    candidateThreadsApi.ts
    referrerThreadsApi.ts
    useCandidateThreads.ts
    useReferrerThreads.ts
    useThreadPolling.ts
```

---

## 27. Candidate UI

Candidate File gains a Threads section.

Candidate can:

- list own Threads
- start a Thread
- open a Thread
- reply
- receive polling updates

Candidate cannot see:

- admin-only controls
- individual HL Admin identity
- admin notes
- Referrer Threads

An unresolved scheduling request may display the existing requirement's action to start a new Thread.

No Thread is created automatically.

---

## 28. HL Admin UI

Candidate File gains an Admin Threads panel.

HL Admin can:

- list Candidate Threads
- start Thread
- read Thread
- reply

Thread forms display a localized notice that the Candidate can read all Thread Messages and that admin notes are separate.

Admin Referral Job and Referrer Account pages gain equivalent Referrer Thread panels.

---

## 29. Referrer UI

Approved Referrers can:

- list Threads attached to their Referral Jobs
- list account-attached Threads
- start Threads
- read Threads
- reply

Non-approved Referrers can read permitted existing Threads but cannot start or post.

No Candidate data is exposed in the Referrer Thread interface.

---

## 30. Localization and RTL

All user-facing strings use i18n keys.

Translations are provided in:

```text
en.json
ar.json
he.json
```

Arabic and Hebrew screens use RTL.

English uses LTR.

Message body and Thread Subject rendering should support mixed-direction text independently of the current UI language.

Thread text is rendered as plain text.

React must not render Thread content using `dangerouslySetInnerHTML`.

Line breaks may be preserved using normal safe text rendering.

---

## 31. Database Migrations

Candidate Service owns migrations for:

```text
candidate_threads
candidate_thread_messages
candidate_thread_notification_state
```

plus any normalized pending-message table required by notification batching.

Job Service owns migrations for:

```text
referrer_threads
referrer_thread_messages
referrer_thread_events
referrer_thread_notification_state
```

plus equivalent batching support.

Each service's migrations must remain independently executable.

---

## 32. Configuration

Backend settings required by this feature may include:

```text
IDENTITY_SERVICE_URL
IDENTITY_INTERNAL_CREDENTIAL
IDENTITY_REQUEST_TIMEOUT_SECONDS

THREAD_NOTIFICATION_WINDOW_MINUTES=30
FRONTEND_BASE_URL
```

Frontend:

```text
VITE_THREAD_POLL_INTERVAL_SECONDS=15
```

All new settings are documented in the appropriate `.env.example`.

No AWS configuration is introduced.

---

## 33. Failure Handling

### Identity unavailable

Operations requiring Identity data return the project's dependency-unavailable error.

No partial mutation should occur where Identity resolution is required before the transaction.

### Notification failure

A successfully committed Message remains committed.

Email failure does not roll back Thread content.

Delivery failure follows the existing transactional-email Delivery State behavior.

### Timeline / Thread Event failure

Timeline/Event creation is part of the Message transaction.

Failure rolls back the Message operation.

### Candidate Thread audit failure

If an HL Admin Thread read requires a File View Audit entry and that entry cannot be written:

- return temporary failure;
- do not return Message content.

---

## 34. Testing Strategy

Tests should be derived from `requirements.md` rather than duplicating all acceptance criteria here.

Primary backend areas:

- thread creation
- message posting
- authorization
- cross-account isolation
- Post_Key idempotency
- concurrent ordering
- pagination/cursors
- Timeline and Thread Events
- Candidate File integration
- audit behavior
- notification batching
- notification restart recovery
- Candidate erasure
- Identity Service failures
- privacy / AI exclusion

Frontend areas:

- Candidate Thread flows
- Admin Thread flows
- Referrer Thread flows
- validation
- polling
- polling cleanup
- unauthorized states
- loading/error/empty states
- EN/AR/HE
- RTL
- mixed-direction Message text

Local end-to-end coverage should include:

```text
HL → Candidate
Candidate → HL

Referrer → HL
HL → Referrer
```

including local email notification behavior.

---

## 35. Local-First Operation

The complete feature must run using the existing local environment:

```text
Docker Compose PostgreSQL
local backend services
local email sink
frontend development environment
```

This spec provisions no:

- SES
- SQS
- additional AWS service
- new microservice

Cloud wiring remains deferred to `infra-baseline`.

---

## 36. Implementation Order

Recommended implementation sequence:

1. Identity Service notification-recipient contract.
2. Candidate Thread models and migration.
3. Candidate Thread service logic.
4. Candidate Thread APIs.
5. Candidate Timeline / File / Audit integration.
6. Job Service Thread models and migration.
7. Referrer Thread service logic and APIs.
8. Referrer Thread Event support.
9. Durable notification batching in both owning services.
10. Thread email templates.
11. Candidate erasure integration.
12. Privacy/AI-path invariant tests.
13. Shared frontend Thread components.
14. Candidate frontend.
15. HL Candidate frontend.
16. Referrer frontend.
17. HL Referrer frontend.
18. i18n / RTL / polling.
19. integration and end-to-end tests.
20. final lint, type-check, migration and build validation.

---

## 37. Requirement Traceability

| Requirements | Design Area |
|---|---|
| 1–5 | Candidate Thread model, APIs, authorization, Candidate File integration |
| 6–9 | Referrer Thread model, APIs and authorization |
| 10–11 | Author labels, immutable Messages, ordering |
| 12 | Candidate Timeline |
| 13 | Referrer Thread Events |
| 14–16 | Notification recipients, batching and email |
| 17 | Privacy and AI isolation |
| 18 | Candidate erasure |
| 19 | Service boundaries and Identity contracts |
| 20 | API behavior and pagination |
| 21 | Candidate frontend |
| 22 | HL Admin frontend |
| 23 | Referrer frontend |
| 24 | Localization, RTL, routing and polling |
| 25 | Local-first operation and automated testing |

---

## 38. Design Decisions

### D1 — No Threads microservice

Threads remain inside the domain service that owns their anchor.

### D2 — Multiple named Threads per anchor

The design follows the approved requirements and supports multiple Threads with a Thread Subject.

### D3 — Immutable Messages

Messages cannot be edited or deleted through normal APIs.

### D4 — Server-derived authorship

Author identity, Role, Author Label, timestamp and position are never trusted from client input.

### D5 — Polling for V1

No WebSockets or server-sent events are introduced.

### D6 — Separate role response schemas

Admin, Candidate and Referrer schemas are separate to reduce accidental data leakage.

### D7 — Durable notification windows

Batching state is stored in PostgreSQL so it survives restart and supports more than one service instance.

### D8 — Existing email transport

The feature adds Thread notification policy and batching, but continues using the existing transactional-email sender abstraction.

### D9 — Thread content excluded from AI

Thread content is not part of matching, scoring, embeddings, RAG or any other AI capability.

---

## 39. Assumptions

This design follows the assumptions already approved in `requirements.md`, including:

- multiple Threads per anchor;
- all Active HL Admins receive Candidate/Referrer-originated notifications;
- Job Service owns Referrer Account Threads;
- non-approved Referrers can read existing permitted Threads but cannot write;
- Candidate Threads remain usable until Candidate erasure;
- Referrer Threads remain available across Job statuses;
- email notifications contain no Message body;
- digest batching uses the configured 30-minute window;
- unresolved scheduling offers a Thread action rather than automatically creating one;
- HL reads of Candidate Thread Messages are audited using the `threads` View Type.

If a product decision changes one of these assumptions, `requirements.md` must be updated before implementation changes.

---

## 40. Definition of Done

The feature is complete when:

- Candidate ↔ HL Threads work end to end.
- Referrer ↔ HL Threads work end to end.
- authorization and ownership are enforced server-side.
- cross-user Thread access is prevented.
- Messages are immutable, ordered and idempotent.
- Timeline and Thread Events are created correctly.
- Immediate and Digest notifications work.
- notification state survives restart.
- Candidate Thread data participates in Candidate erasure.
- Thread content is excluded from all AI paths.
- Candidate, Admin and Referrer frontend flows work.
- EN/AR/HE and RTL behavior work.
- polling works without push infrastructure.
- service migrations apply cleanly.
- backend and frontend tests pass.
- lint, formatting, type checks and builds pass.
- the full feature runs locally without AWS.
