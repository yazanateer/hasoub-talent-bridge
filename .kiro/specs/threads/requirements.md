# Requirements Document

**Status:** approved (2026-11-19)

## Introduction

This feature delivers threads for Hasoub Talent Bridge (roadmap spec 9, PRD §10
and decision D-2). A thread is a conversation attached to an object. There is no
free-standing inbox. Two kinds of conversation exist in version 1:

- **Candidate ↔ HL**, attached to a candidate file.
- **Referrer ↔ HL**, attached to a referral job or to the Referrer's account.

HL Admins see every thread and can post in any of them. Every post carries a
label that says who wrote it. There are no Candidate ↔ Referrer threads. A
Referrer never reaches a candidate, and questions about a referral go to HL.
Each message triggers an email notification, sent immediately for the first
message after a quiet period and then as a 30-minute digest (PRD §10). Candidate
thread activity appears on the Candidate_Timeline.

No sixth microservice is introduced. Each service owns the thread data of the
domain it already owns, and neither service reads the other's data:

- `candidate-service` owns Candidate_Threads, their messages, their timeline
  entries and their notification state, because the candidate file is its
  aggregate.
- `job-service` owns Referrer_Threads, their messages, their activity log and
  their notification state, because jobs and referrer job operations are its
  domain.
- `identity-service` remains the source of truth for sessions, roles, email
  addresses and preferred languages. Both services reach it only through its
  published contracts, using the typed clients already in their `app/clients/`
  packages.

Email goes through the existing `transactional-email` capability (spec 3). That
spec's requirements and design deliberately deferred the digest and batching
primitive to this spec, and the shared email package contains none. The
"existing batching behavior" is therefore the single-message send path, its
Delivery_States, idempotency and bounded retries. The 30-minute batching rule
is specified here (Requirements 14 to 16) and must be built on top of that
path. The batching rule contains notification policy and stays in the owning
services. This is recorded as assumption A1.

The platform invariants apply to threads and are testable:

- A Candidate never receives admin notes, the one-on-one write-up or any
  internal assessment. Thread messages are visible to every participant by
  design, so a thread has no HL-only messages and offers no way to copy
  admin-internal content into a message.
- Thread content never enters an AI path. It is not an AI input, embedding or
  retrieval source, and it is not part of any internal contract served to
  `ai-matching-service`.
- Role-restricted response shapes are separate schemas. Authorization is a
  router-level role check plus a service-layer row-level rule. Both always
  apply.
- Every state-changing thread action is logged with actor and timestamp.

All user-facing screens exist in English, Arabic and Hebrew with RTL support.
Updates arrive by polling. No push channel is used. Everything runs locally
against Docker Compose Postgres and the local email sink. This spec provisions
no AWS resource.

### Scope boundaries

In scope:

- Candidate_Threads attached to a Candidate_Record, owned by `candidate-service`.
- Referrer_Threads attached to a referral Job or to a Referrer's account, owned
  by `job-service`.
- Thread and message creation, listing and reading, with polling support.
- The server-side authorization and visibility matrix for both thread kinds.
- Labelled posts.
- Email notifications with the immediate-then-digest batching rule.
- Candidate timeline entries for Candidate_Thread activity and an append-only
  Thread_Event log for Referrer_Thread activity.
- Declaring the Candidate_Thread section of the candidate file and its
  visibility, adding thread data to Erasure and adding thread views to the file
  view audit log (the hooks that `candidate-file-and-admin-notes` left to this
  spec).
- Additive identity contracts needed to notify HL recipients and referrers.
- Frontend pages for Candidates, HL Admins and Referrers in EN/AR/HE with RTL.

Out of scope (owned elsewhere or deferred):

- **Candidate ↔ Referrer threads** (PRD §10, §14 Phase 2) and any thread between
  two Candidates or two Referrers.
- **Threads attached to applications or to a referral that is not a job** (PRD
  D-2 lists "referral" as an attachable object). Version 1 attaches threads to
  candidate files, referral jobs and Referrer accounts only (see Open Question 2).
- **A free-standing inbox**, global search over messages, and message search.
- **Attachments, images, reactions, editing, deleting, @mentions and rich
  text.** Messages are plain text and immutable.
- **Push channels**, including WebSockets and server push.
- **Per-user notification-frequency settings** (deferred by spec 3, not in PRD
  §10).
- **Unread counts and read receipts.**
- **Dashboard queues** such as "awaiting HL reply" (owned by
  `admin-dashboard-and-analytics`, spec 11).
- **Automatic or AI-generated messages**, and any use of thread content by AI.
- **Authentication, accounts, roles and sessions** (spec 1).
- **The one-on-one scheduling flow itself** (spec 5). This spec only adds the
  entry point to a thread after an Unresolved Scheduling_Request.
- **Email transport, templates infrastructure and SES** (spec 3 and
  `infra-baseline`, spec 12). This spec adds Templates only.
- **AWS infrastructure**, including SQS (spec 12).

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Candidate_Service**: The `candidate-service` backend application. Owner of
  Candidate_Threads.
- **Job_Service**: The `job-service` backend application. Owner of
  Referrer_Threads.
- **Identity_Service**: The `identity-service` backend application. Source of
  truth for Accounts, Roles, Sessions, email addresses and Recipient_Locale.
- **Frontend**: The React single-page application that talks to the Platform
  through a single public API origin.
- **Email_Capability**: The reusable transactional-email capability of
  `transactional-email` (spec 3), including its Email_Sender_Interface,
  Templates, Delivery_States, Idempotency_Key and Dedup_Window.
- **Role**: One of exactly three values: `HL_Admin`, `Candidate`, `Referrer`.
- **HL_Admin**, **Candidate**, **Referrer**: Accounts with the corresponding
  Role.
- **Account_Identifier**: The stable identifier issued by Identity_Service for an
  Account.
- **Session**: An authenticated context carrying the Account_Identifier and Role
  of the acting Account.
- **Candidate_Record**, **Lifecycle_State**, **Candidate_Timeline**,
  **Candidate_File**, **Candidate_File_Admin**, **Candidate_File_Self**,
  **File_View_Audit_Log**, **View_Type**, **Erasure**, **Erasure_Tombstone**,
  **Deletion_Request**: As defined in `candidate-file-and-admin-notes` and
  `candidate-registration-and-review`.
- **Job**, **Referral_Job**, **HL_Posted_Job**, **Job_Status**: As defined in
  `referrers-and-jobs`. A Referral_Job has `posted_by` set to the posting
  Referrer's Account_Identifier.
- **Approval_State**: The Referrer approval state defined in
  `referrers-and-jobs` (`Pending_Approval`, `Approved` and the other values it
  defines), read through the Identity_Service standing contract.
- **Scheduling_Request**, **Unresolved**: As defined in `one-on-one-scheduling`.
  `Unresolved` is the terminal status of a Scheduling_Request whose
  Counter_Proposal was rejected.
- **Thread**: A conversation attached to exactly one Thread_Anchor, with a
  Thread_Subject, a Thread_Kind and an ordered list of Messages.
- **Thread_Kind**: Exactly one of `Candidate_Thread` or `Referrer_Thread`.
- **Candidate_Thread**: A Thread attached to a Candidate_Record. Its
  Participants are the Candidate linked to that record and HL.
- **Referrer_Thread**: A Thread attached to a Referral_Job or to a Referrer
  Account. Its Participants are that Referrer and HL.
- **Thread_Anchor**: The object a Thread is attached to: a Candidate_Record, a
  Referral_Job or a Referrer Account. A Thread has exactly one Thread_Anchor,
  fixed at creation.
- **Participant**: A party entitled to read and post in a Thread. HL is a
  Participant of every Thread. HL is represented by every HL_Admin.
- **Thread_Subject**: A short plain-text title entered by the Thread's creator.
- **Message**: One plain-text post in a Thread, with a body, an Author_Label, an
  author Account_Identifier and a creation timestamp. A Message is immutable
  once created.
- **Author_Label**: Exactly one of `HL`, `Candidate` or `Referrer`, derived on
  the server from the author's Role when the Message is created.
- **Thread_Admin_View**, **Thread_Candidate_View**, **Thread_Referrer_View**:
  The response shapes of a Thread and its Messages for an HL_Admin, a Candidate
  and a Referrer respectively. They are separate schemas.
- **Message_Cursor**: An opaque position in a Thread's Message order. A client
  uses it to request only the Messages after a known Message.
- **Thread_Event**: An append-only record of Thread activity (thread started,
  message posted) in Job_Service, with an event type, an actor identifier, an
  Author_Label, a Thread identifier and a timestamp.
- **Notification_Recipient**: An Account that must be told about a Message: a
  Participant of the Thread other than the Message's author. For a Message
  written by a Candidate or a Referrer, the recipients are the
  HL_Notification_Recipients. For a Message written by an HL_Admin, the
  recipient is the Candidate or Referrer who owns the Thread's Thread_Anchor.
- **HL_Notification_Recipients**: The Active HL_Admin Accounts, resolved through
  Identity_Service's published contract (assumption A5).
- **Notification_Window**: For one Thread and one Notification_Recipient, the
  period after a notification is sent during which further Messages are
  collected instead of sent.
- **Window_Length**: The configured duration of a Notification_Window. The
  default is 30 minutes.
- **Immediate_Notification**: The email sent for one Message when the
  Notification_Recipient has no open Notification_Window for the Thread.
- **Digest_Notification**: The single email sent when a Notification_Window ends
  with one or more collected Messages. It reports the number of Messages
  collected, and carries no Message body.
- **Notification_State**: The durable per-Thread, per-Notification_Recipient
  record of the open Notification_Window and its collected Messages.
- **Thread_Link**: The Frontend address of a Thread, embedded in notification
  emails. It is built from a configured Frontend base address.
- **AI_Path**: Any prompt, embedding, vector index, retrieval index, search
  index, matching input or other input to a model or to `ai-matching-service`,
  including any payload sent to or readable by `ai-matching-service`.
- **Internal_Content**: Admin notes of either tier, the one-on-one write-up,
  internal review rationale and any internal assessment.
- **Poll_Interval**: The configured interval at which the Frontend re-requests
  new Messages for an open Thread. The default is 15 seconds.

- **Post_Key**: A client-supplied idempotency string of 1 to 64 characters after
  trimming leading and trailing whitespace, sent with a post. Two posts by the
  same author in the same Thread that carry the same Post_Key resolve to one
  Message.

## Requirements

### Requirement 1: Start a Candidate_Thread

**User Story:** As an HL Admin or a Candidate, I want to start a conversation on a candidate file, so that HL and the candidate can talk about the candidate's journey in one place.

#### Acceptance Criteria

1. WHEN an HL_Admin submits a valid Thread_Subject and a valid first Message body for an existing, non-erased Candidate_Record, THE Candidate_Service SHALL create a Candidate_Thread attached to that Candidate_Record together with the first Message, labelled `HL`, and SHALL return the created Thread and its first Message with a success result.
2. WHEN a Candidate submits a valid Thread_Subject and a valid first Message body through a Session whose Account_Identifier is linked to a non-erased Candidate_Record, THE Candidate_Service SHALL create a Candidate_Thread attached to that Candidate_Record together with the first Message, labelled `Candidate`, and SHALL return the created Thread and its first Message with a success result.
3. THE Candidate_Service SHALL derive the Thread_Anchor of a Candidate-created Candidate_Thread solely from the Session's Account_Identifier and SHALL NOT accept a Candidate_Record identifier from a Candidate. IF a Candidate supplies a Candidate_Record identifier, THEN THE Candidate_Service SHALL reject the request with a forbidden result (consistent with Requirement 4 criterion 5) and SHALL NOT create a Thread or a Message.
4. THE Candidate_Service SHALL allow a Candidate_Thread to be started in each of the Lifecycle_States of the Candidate_Record, including `Registered` and `Declined`, until the Candidate_Record is erased (assumption A7).
5. THE Candidate_Service SHALL allow more than one Candidate_Thread on the same Candidate_Record (assumption A2), with no maximum number of Candidate_Threads per Candidate_Record enforced by this requirement.
6. IF a Thread_Subject, after trimming leading and trailing whitespace, has length 0 or more than 200 characters (counted as Unicode characters), THEN THE Candidate_Service SHALL reject the request with a validation error identifying the subject field and SHALL NOT create a Thread or a Message.
7. IF a first Message body, after trimming leading and trailing whitespace, has length 0 or more than 5000 characters (counted as Unicode characters), THEN THE Candidate_Service SHALL reject the request with a validation error identifying the body field and SHALL NOT create a Thread or a Message.
8. IF an HL_Admin names a Candidate_Record that does not exist or has been erased, THEN THE Candidate_Service SHALL reject the request with a not-found result and SHALL NOT create a Thread or a Message.
9. IF a Candidate has no Candidate_Record or the linked Candidate_Record has been erased, THEN THE Candidate_Service SHALL reject a thread-start request with a not-found result and SHALL NOT create a Thread or a Message.
10. THE Candidate_Service SHALL create a Thread and its first Message atomically, such that either both are persisted or neither is. IF persisting either fails, THEN THE Candidate_Service SHALL return an error result indicating a temporary failure and SHALL leave no Thread or Message persisted.
11. WHEN THE Candidate_Service creates a Candidate_Thread, THE Candidate_Service SHALL derive the Author_Label, the author Account_Identifier and the creation timestamp on the server from the Session and the server clock, and SHALL ignore any value for these fields supplied by the client.

### Requirement 2: Post in a Candidate_Thread

**User Story:** As an HL Admin or a Candidate, I want to reply in an existing conversation, so that HL and the candidate can continue it.

#### Acceptance Criteria

1. WHEN an HL_Admin submits a valid Message body for an existing Candidate_Thread, THE Candidate_Service SHALL append a Message to that Thread labelled `HL`, whichever Candidate_Record the Thread is attached to, and SHALL return the created Message with its Author_Label, creation timestamp and position in the Thread's Message order. A valid Message body is one that satisfies criterion 4.
2. WHEN a Candidate submits a valid Message body for a Candidate_Thread attached to the Candidate_Record linked to the Session's Account_Identifier, THE Candidate_Service SHALL append a Message to that Thread labelled `Candidate` and SHALL return the created Message in the Thread_Candidate_View.
3. THE Candidate_Service SHALL order the Messages of a Thread ascending by position, where the position is assigned in append order when the Message is persisted and creation timestamps do not decrease with increasing position (Requirement 11 criteria 7 and 8), such that repeated reads of an unchanged Thread return the same order.
4. IF a Message body, after trimming leading and trailing whitespace, has length 0 or more than 5000 characters, THEN THE Candidate_Service SHALL reject the request with a validation error identifying the body field and SHALL NOT append a Message or change the Thread's Message count.
5. IF a Candidate posts in a Candidate_Thread that does not exist or is attached to a Candidate_Record other than the Candidate's own, THEN THE Candidate_Service SHALL reject the request with a not-found result that is identical for both cases and does not reveal whether the Thread exists, and SHALL NOT append a Message.
6. IF an HL_Admin posts in a Candidate_Thread that does not exist, THEN THE Candidate_Service SHALL reject the request with a not-found result and SHALL NOT append a Message.
7. IF the Candidate_Record of a Candidate_Thread has been erased, THEN THE Candidate_Service SHALL reject a post in that Thread, by an HL_Admin or a Candidate, with a not-found result and SHALL NOT append a Message.
8. WHEN a client resubmits a post that carries the same client-supplied Post_Key as an earlier post by the same author in the same Thread, THE Candidate_Service SHALL return the originally created Message, unchanged and even if the resubmitted body differs, and SHALL NOT append a second Message.
9. THE Candidate_Service SHALL NOT allow a Message to be edited or deleted through any API. The only removal path is Erasure under Requirement 18.
10. WHEN two posts are submitted to the same Thread concurrently, THE Candidate_Service SHALL persist both, each with a distinct position in the Thread's Message order, such that the Thread's Message count increases by exactly 2 and no post is lost.
11. IF a post carries a Post_Key that, after trimming leading and trailing whitespace, has length 0 or more than 64 characters, THEN THE Candidate_Service SHALL reject the request with a validation error identifying the Post_Key field and SHALL NOT append a Message.
12. THE Candidate_Service SHALL derive the Author_Label and the author Account_Identifier of a posted Message solely from the Session's Role and Account_Identifier, and SHALL ignore any Author_Label or author identifier supplied in the request.
13. IF a Message cannot be persisted, THEN THE Candidate_Service SHALL return an error result indicating a temporary failure and SHALL leave the Thread, its Message count and its Messages unchanged.

### Requirement 3: Read and list Candidate_Threads

**User Story:** As an HL Admin or a Candidate, I want to list the conversations on a candidate file and read their messages, so that I can follow what has been said.

#### Acceptance Criteria

1. WHEN an HL_Admin requests the Threads of an existing Candidate_Record, THE Candidate_Service SHALL return every Candidate_Thread attached to it. Each entry SHALL carry the Thread identifier, the Thread_Subject, the creation timestamp, the last-Message timestamp (the creation timestamp of the Thread's most recent Message) and the Message count (the total number of Messages in the Thread). The entries SHALL be ordered by last-Message timestamp descending, with ties broken by Thread identifier ascending.
2. WHEN a Candidate requests their own Threads, THE Candidate_Service SHALL return the Candidate_Threads attached to the Candidate_Record linked to the Session's Account_Identifier, in the same order and with the same summary fields.
3. WHEN an HL_Admin or the owning Candidate requests one Thread without a Message_Cursor, THE Candidate_Service SHALL return the first page of its Messages, in the order defined by Requirement 2 criterion 3, with at most 100 Messages per page. IF the Thread has more Messages than the returned page holds, THEN each page SHALL carry a Message_Cursor identifying its last Message, such that requesting with that Message_Cursor returns the next page, and the final page SHALL carry no indication of a further page.
4. WHERE a request supplies a valid Message_Cursor, THE Candidate_Service SHALL return only the Messages positioned after the Message that the Message_Cursor identifies in the order defined by Requirement 2 criterion 3, at most 100 per page, and SHALL NOT return the identified Message or any earlier Message. IF there are no such Messages, THEN THE Candidate_Service SHALL return an empty list with a success result and the supplied Message_Cursor unchanged.
5. IF a Candidate_Record has no Candidate_Thread, THEN THE Candidate_Service SHALL return an empty list with a success result.
6. IF a request supplies a Message_Cursor that is malformed or identifies a Message that does not belong to the requested Thread, THEN THE Candidate_Service SHALL reject the request with a validation error, SHALL NOT return any Message, and SHALL NOT reveal any content of the Thread to which the Message_Cursor belongs.
7. IF a Candidate requests a Thread that does not exist or belongs to another Candidate_Record, THEN THE Candidate_Service SHALL reject the request with a not-found result that does not reveal whether the Thread exists.
8. THE Candidate_Service SHALL NOT change any Thread, Message, Notification_State or Candidate_Timeline when a Participant reads or lists Threads. The only write permitted on a read is the File_View_Audit_Log entry required by Requirement 5 criterion 3.
9. IF an HL_Admin requests the Threads of a Candidate_Record that does not exist or has been erased, or requests a Thread that does not exist or whose Candidate_Record has been erased, THEN THE Candidate_Service SHALL reject the request with a not-found result and SHALL NOT return any Thread or Message.
10. IF a Candidate who has no linked Candidate_Record requests their own Threads, THEN THE Candidate_Service SHALL reject the request with a not-found result.
11. WHEN a Thread list contains more than 100 Candidate_Threads, THE Candidate_Service SHALL return at most 100 entries per page in the order defined by criterion 1, with a documented way to request the next page, such that following every page returns each Candidate_Thread exactly once.

### Requirement 4: Candidate_Thread authorization and visibility

**User Story:** As HasoubLabs, I want every candidate-thread operation authorized on the server, so that no role can see or do more than intended.

#### Acceptance Criteria

1. THE Candidate_Service SHALL enforce every Candidate_Thread operation as a router-level Role check plus a service-layer rule that confirms the acting Role and, for a Candidate, that the Thread belongs to the Candidate_Record linked to the Session's Account_Identifier, such that the protected logic does not run when only one of the two checks is satisfied.
2. IF a Candidate_Thread request is received through a Session whose Role is `Referrer`, THEN THE Candidate_Service SHALL reject it with a forbidden result and SHALL NOT return any Thread or Message.
3. IF a Candidate_Thread request is received through a Session whose Role is not one of `HL_Admin`, `Candidate` or `Referrer`, THEN THE Candidate_Service SHALL reject it with a forbidden result and SHALL NOT return any Thread or Message.
4. IF a Candidate_Thread request presents no authenticated Session, THEN THE Candidate_Service SHALL reject it with an unauthenticated result and SHALL NOT return any Thread or Message.
5. IF a Candidate requests a Candidate_Thread endpoint addressed by Candidate_Record identifier, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT return any Thread or Message, even when the identifier belongs to the Candidate's own Candidate_Record.
6. THE Candidate_Service SHALL return Candidate_Thread data to an HL_Admin in a Thread_Admin_View and to a Candidate in a Thread_Candidate_View, as separate schemas.
7. THE Candidate_Service SHALL include the author Account_Identifier of every Message in the Thread_Admin_View.
8. THE Candidate_Service SHALL NOT include the author Account_Identifier or any other identifying attribute of an HL_Admin author of a Message in the Thread_Candidate_View (assumption A4).
9. THE Candidate_Service SHALL NOT offer any operation that creates a Message visible to only some Participants of a Thread, such that every Message of a Thread is readable by every Participant.
10. THE Candidate_Service SHALL NOT offer any operation that copies an Admin_Note body, the one-on-one write-up or any other Internal_Content into a Thread or a Message.
11. IF Identity_Service is unavailable, returns an error, or does not respond within the configured timeout (default 5 seconds) when the Candidate_Service must resolve a Session, THEN THE Candidate_Service SHALL reject the dependent request with a dependency-unavailable result, SHALL NOT return any Thread or Message, and SHALL leave every Thread, Message and Notification_State unchanged.
12. THE Candidate_Service SHALL enforce every rule in this requirement server-side, independently of any Frontend behavior.
13. THE Candidate_Service SHALL NOT include any Message body, Thread_Subject or Thread identifier belonging to another Candidate_Record in any response body, error message, validation message or response header returned to a Candidate.

### Requirement 5: Candidate file integration and file view audit

**User Story:** As an HL Admin, I want the conversations shown on the candidate file and my reading of them recorded, so that the file stays complete and access stays accountable.

#### Acceptance Criteria

1. THE Candidate_Service SHALL include in the Candidate_File_Admin the summary of every Candidate_Thread attached to the Candidate_Record, each consisting of exactly the Thread identifier, Thread_Subject, last-Message timestamp and Message count, ordered as defined in Requirement 3 criterion 1, and SHALL include an empty list when the Candidate_Record has no Candidate_Thread.
2. THE Candidate_Service SHALL declare the Threads section of the Candidate_File as Candidate-visible and SHALL include in the Candidate_File_Self, in the same order, the same four summary fields of only those Candidate_Threads attached to the Candidate_Record linked to the Session's Account_Identifier, with no author Account_Identifier, no Message body and no HL_Admin identity, and an empty list when there are none.
3. WHEN the Candidate_Service returns one or more Messages of a Candidate_Thread to an HL_Admin in a single response, THE Candidate_Service SHALL append exactly one File_View_Audit_Log entry with View_Type `threads` for that response, carrying exactly the HL_Admin's Account_Identifier, the Candidate_Record identifier and the timestamp (assumption A9). A response that returns zero Messages, a response to a rejected request, and the response to a post SHALL NOT produce an entry.
4. THE Candidate_Service SHALL NOT append a File_View_Audit_Log entry when a Candidate reads their own Threads or Messages, or when an HL_Admin or a Candidate receives only Thread summaries.
5. THE Candidate_Service SHALL NOT include any Message body, Thread_Subject, Thread identifier or Candidate_Profile field in a File_View_Audit_Log entry.
6. IF the File_View_Audit_Log entry for an HL_Admin's thread read cannot be persisted, THEN THE Candidate_Service SHALL return no Message in the response, SHALL return an error result indicating a temporary failure, and SHALL leave every Thread, Message and Notification_State unchanged.
7. THE Candidate_Service SHALL exclude every Candidate_Thread Message body and Thread_Subject from the File_View_Audit_Log, the AI_Notes_Contract and every other internal-service contract, consistent with Requirement 17 criteria 1 to 3.
8. WHEN the `threads` View_Type is introduced, THE Candidate_Service SHALL keep every existing File_View_Audit_Log entry and every existing View_Type value unchanged and SHALL accept `threads` as a valid View_Type.
9. IF a Candidate_Record has been erased, THEN THE Candidate_Service SHALL return no Candidate_Thread summary in any Candidate_File response and SHALL append no `threads` File_View_Audit_Log entry for it.

### Requirement 6: Start a Referrer_Thread

**User Story:** As an HL Admin or a Referrer, I want to start a conversation about a referral job or about the Referrer's account, so that HL and the referrer can talk without involving candidates.

#### Acceptance Criteria

1. WHEN an HL_Admin submits a Thread_Subject and a first Message body for an existing Referral_Job, THE Job_Service SHALL create a Referrer_Thread attached to that Referral_Job together with the first Message, labelled `HL`, and return the created Thread with its first Message.
2. WHEN a Referrer submits a Thread_Subject and a first Message body for a Referral_Job whose `posted_by` equals the Session's Account_Identifier, THE Job_Service SHALL create a Referrer_Thread attached to that Referral_Job together with the first Message, labelled `Referrer`, and return the created Thread with its first Message.
3. WHEN a Referrer submits a Thread_Subject and a first Message body without naming a Job, THE Job_Service SHALL create a Referrer_Thread attached to the Referrer's own Account together with the first Message, labelled `Referrer`, deriving the Thread_Anchor solely from the Session's Account_Identifier and SHALL NOT accept an Account identifier from a Referrer.
4. WHEN an HL_Admin submits a Thread_Subject and a first Message body for the Account of an existing Referrer, THE Job_Service SHALL create a Referrer_Thread attached to that Account together with the first Message, labelled `HL`, and return the created Thread with its first Message.
5. IF an HL_Admin names an HL_Posted_Job in a thread-start request, THEN THE Job_Service SHALL reject the request with a validation error indicating that the Job has no Referrer, and SHALL NOT create a Thread or a Message.
6. IF an HL_Admin names a Job that does not exist in a thread-start request, THEN THE Job_Service SHALL reject the request with a not-found result and SHALL NOT create a Thread or a Message.
7. IF a Referrer names a Job that does not exist, a Job posted by another Account, or an HL_Posted_Job, THEN THE Job_Service SHALL reject the request with the same not-found result in all three cases, such that the result does not reveal whether the Job exists, and SHALL NOT create a Thread or a Message.
8. IF an HL_Admin names a Referrer Account that Identity_Service does not recognize as a Referrer, THEN THE Job_Service SHALL reject the request with a not-found result and SHALL NOT create a Thread or a Message.
9. WHILE a Referrer's Approval_State is not `Approved`, THE Job_Service SHALL reject a Referrer's thread-start request with a forbidden result and SHALL NOT create a Thread or a Message, using the same standing check that `referrers-and-jobs` Requirement 6 applies to referral job writes, and evaluating this check before the Job lookup of criteria 6 and 7 (assumption A6).
10. IF a Thread_Subject, after trimming leading and trailing whitespace, has length 0 or more than 200 characters, or a first Message body, after trimming leading and trailing whitespace, has length 0 or more than 5000 characters (the rules of Requirement 1 criteria 6 and 7), THEN THE Job_Service SHALL reject the request with a validation error identifying the failing field and SHALL NOT create a Thread or a Message.
11. THE Job_Service SHALL allow more than one Referrer_Thread on the same Thread_Anchor, including when an earlier Referrer_Thread on that Thread_Anchor exists.
12. THE Job_Service SHALL create a Thread and its first Message atomically, such that either both are persisted or neither is.
13. THE Job_Service SHALL allow a Referrer_Thread to be started on a Referral_Job in every Job_Status (`Open`, `Paused` and `Closed`, as defined in `referrers-and-jobs`), subject to the standing check of criterion 9 (assumption A8).

### Requirement 7: Post in a Referrer_Thread

**User Story:** As an HL Admin or a Referrer, I want to reply in an existing conversation, so that HL and the referrer can continue it.

#### Acceptance Criteria

1. WHEN an HL_Admin submits a valid Message body for an existing Referrer_Thread, THE Job_Service SHALL append a Message to that Thread labelled `HL`, whichever Referral_Job or Referrer Account the Thread is attached to.
2. WHEN a Referrer submits a valid Message body for a Referrer_Thread whose Thread_Anchor is a Referral_Job whose `posted_by` equals the Session's Account_Identifier, or is the Referrer's own Account, THE Job_Service SHALL append a Message to that Thread labelled `Referrer`.
3. THE Job_Service SHALL order the Messages of a Referrer_Thread as defined in Requirement 2 criterion 3 (ascending by position, with creation timestamps that do not decrease with increasing position).
4. IF a Message body, after trimming leading and trailing whitespace, has length 0 or more than 5000 characters (Requirement 2 criterion 4), THEN THE Job_Service SHALL reject the request with a validation error identifying the body field and SHALL NOT append a Message.
5. IF a Referrer posts in a Referrer_Thread that does not exist or whose Thread_Anchor belongs to another Referrer, THEN THE Job_Service SHALL reject the request with a not-found result that does not reveal whether the Thread exists, and SHALL NOT append a Message.
6. WHILE a Referrer's Approval_State is not `Approved`, THE Job_Service SHALL reject a post by that Referrer with a forbidden result and SHALL NOT append a Message (assumption A6).
7. WHEN a client resubmits a post that carries the same client-supplied Post_Key as an earlier post by the same author in the same Thread, THE Job_Service SHALL return the originally created Message, unchanged, and SHALL NOT append a second Message, as defined in Requirement 2 criterion 8 (Post_Key validation of 1 to 64 characters after trimming, as in Requirement 2 criterion 11).
8. THE Job_Service SHALL NOT allow a Message to be edited or deleted through any API.
9. WHEN two posts are submitted to the same Thread concurrently, THE Job_Service SHALL persist both with distinct positions in the Thread's Message order and SHALL NOT lose or reject either post.
10. IF an HL_Admin posts in a Referrer_Thread that does not exist, THEN THE Job_Service SHALL reject the request with a not-found result and SHALL NOT append a Message.
11. IF Identity_Service is unavailable, returns an error or does not respond within the configured timeout when the Job_Service must resolve the Referrer's Approval_State for a post, THEN THE Job_Service SHALL reject the request with a dependency-unavailable result and SHALL NOT append a Message.
12. IF a post request to a Referrer_Thread is received through a Session whose Role is not `HL_Admin` or `Referrer`, THEN THE Job_Service SHALL reject it with a forbidden result and SHALL NOT append a Message (see Requirement 9).

### Requirement 8: Read and list Referrer_Threads

**User Story:** As an HL Admin or a Referrer, I want to list my conversations and read their messages, so that I can follow what has been said.

#### Acceptance Criteria

1. WHEN an HL_Admin requests the Threads of an existing Referral_Job or of an existing Referrer Account, THE Job_Service SHALL return every Referrer_Thread attached to that Thread_Anchor, each with its Thread_Subject, creation timestamp, last-Message timestamp and Message count, ordered by last-Message timestamp descending with a stable tie-break, as defined in Requirement 3 criterion 1.
2. WHEN a Referrer requests their own Threads, THE Job_Service SHALL return every Referrer_Thread attached to a Referral_Job whose `posted_by` equals the Session's Account_Identifier and every Referrer_Thread attached to the Referrer's own Account, in a single list with the same summary fields and ordering as criterion 1.
3. WHEN an HL_Admin or the owning Referrer requests one Thread, THE Job_Service SHALL return its Messages in the order defined by Requirement 2 criterion 3, in pages of at most 100 Messages, with a way to retrieve every following page.
4. WHERE a request supplies a Message_Cursor, THE Job_Service SHALL return only the Messages positioned after the Message that the Message_Cursor identifies, and SHALL return an empty list with a success result when there are none, as defined in Requirement 3 criterion 4.
5. IF a request supplies a Message_Cursor that is malformed or does not belong to the requested Thread, THEN THE Job_Service SHALL reject the request with a validation error, as defined in Requirement 3 criterion 6.
6. WHERE a Thread_Anchor has no Referrer_Thread, THE Job_Service SHALL return an empty list with a success result.
7. IF a Referrer requests a Thread that does not exist or whose Thread_Anchor belongs to another Referrer, THEN THE Job_Service SHALL reject the request with a not-found result that does not reveal whether the Thread exists.
8. WHILE a Referrer's Approval_State is not `Approved`, THE Job_Service SHALL allow that Referrer to read, with a success result, the Referrer_Threads attached to the Referrer's own Account and to the Referral_Jobs the Referrer posted (assumption A6).
9. THE Job_Service SHALL NOT change any Thread, Message, Thread_Event or Notification_State when a Participant reads a Thread or lists Threads.
10. IF an HL_Admin requests the Threads of a Referral_Job or Referrer Account that does not exist, or requests a Thread that does not exist, THEN THE Job_Service SHALL reject the request with a not-found result and SHALL NOT return any Thread or Message.
11. IF an HL_Admin requests the Threads of an HL_Posted_Job, THEN THE Job_Service SHALL reject the request with a validation error stating that the Job has no Referrer, consistent with Requirement 6 criterion 5.

### Requirement 9: Referrer_Thread authorization and visibility

**User Story:** As HasoubLabs, I want every referrer-thread operation authorized on the server, so that candidates never enter referrer conversations and referrers never reach candidates.

#### Acceptance Criteria

1. THE Job_Service SHALL enforce every Referrer_Thread operation (start, post, list, read) as a router-level Role check plus a service-layer rule that confirms the acting Role and, for a Referrer, that the Thread_Anchor is the Referrer's own Account or a Referral_Job whose `posted_by` equals the Session's Account_Identifier, such that the protected logic does not run, and no Thread, Message, Thread_Event or Notification_State is created, changed or returned, when only one of the two checks is satisfied.
2. IF a Referrer_Thread request is received through a Session whose Role is `Candidate`, THEN THE Job_Service SHALL reject it with a forbidden result, SHALL NOT return any Thread, Thread_Subject or Message, and SHALL NOT create or change any Thread, Message or Thread_Event.
3. IF a Referrer_Thread request is received through a Session whose Role claim is missing, empty or not one of `HL_Admin`, `Candidate` or `Referrer`, THEN THE Job_Service SHALL reject it with a forbidden result and SHALL NOT return any Thread or Message.
4. IF a Referrer_Thread request presents no Session, an expired Session or a Session that Identity_Service reports as invalid, THEN THE Job_Service SHALL reject it with an unauthenticated result and SHALL NOT return any Thread or Message.
5. THE Job_Service SHALL return Referrer_Thread data to an HL_Admin in a Thread_Admin_View and to a Referrer in a Thread_Referrer_View, as separate schemas, and SHALL include in the Thread_Admin_View the author Account_Identifier of every Message.
6. THE Job_Service SHALL NOT include the author Account_Identifier, or any other field that identifies an individual HL_Admin, of an `HL` Message in the Thread_Referrer_View.
7. THE Job_Service SHALL NOT return, in any Referrer_Thread response, any Candidate_Record identifier, Candidate Account_Identifier, Candidate name, Candidate email address, CV content, application detail or other Candidate_Profile field.
8. IF a Referrer's Referrer_Thread request supplies a Candidate_Record identifier, a Candidate_Thread identifier or a Referrer Account identifier (including the Referrer's own) as the addressed target, THEN THE Job_Service SHALL reject it with a forbidden result and SHALL NOT return, create or change any Thread or Message.
9. IF a Referrer_Thread request supplies a Participant, recipient or visibility value in its body or parameters, THEN THE Job_Service SHALL reject it with a validation error identifying that field and SHALL NOT create or change any Thread or Message, such that the Participants of a Referrer_Thread are always exactly the Referrer who owns the Thread_Anchor and HL.
10. THE Job_Service SHALL make every Message of a Referrer_Thread readable by every Participant of that Thread and SHALL offer no operation that creates a Message visible to only some Participants.
11. IF Identity_Service is unavailable, returns an error or does not respond within the configured timeout when the Job_Service must resolve a Session or a Referrer's standing, THEN THE Job_Service SHALL reject the dependent request with a dependency-unavailable result, SHALL NOT return any Thread or Message, and SHALL NOT create or change any Thread or Message.
12. THE Job_Service SHALL derive the acting Role, author and Author_Label of every Referrer_Thread request only from the Session and SHALL ignore any client-supplied role, author or label value as defined in Requirement 10 criterion 2, such that a request sent directly to the Job_Service with such a value produces the same result as one sent without it.
13. THE Job_Service SHALL NOT include any Message body, Thread_Subject or Thread identifier belonging to another Referrer in any error message, validation message or response header returned to a Referrer, and SHALL return a response to a Referrer for a Thread owned by another Referrer that is identical in status and body to the response for a Thread that does not exist.
14. IF a Candidate requests a Job list or Job detail through candidate job browsing, THEN THE Job_Service SHALL NOT include any Thread, Thread_Subject, Message or Thread count in the response.
15. IF a Referrer_Thread request is rejected under criteria 1 to 4, 8, 9 or 11, THEN THE Job_Service SHALL NOT send or queue any thread notification as a result of that request.

### Requirement 10: Labelled posts

**User Story:** As a participant, I want every message to show who wrote it, so that I always know whether HL, the candidate or the referrer is speaking.

#### Acceptance Criteria

1. WHEN a Message is created, THE service that owns the Thread SHALL set its Author_Label from the author's Role: `HL` for `HL_Admin`, `Candidate` for `Candidate` and `Referrer` for `Referrer`.
2. WHEN a Message-creation or thread-start request body contains an author, Role or Author_Label field, THE service that owns the Thread SHALL ignore that field and SHALL derive the author, Role and Author_Label only from the Session, such that the stored Message is identical to one created from a request without those fields.
3. THE service that owns the Thread SHALL return exactly one Author_Label, with a value of `HL`, `Candidate` or `Referrer`, on every Message in every response shape, including the first Message returned on thread start, Message lists and Message_Cursor poll responses.
4. WHEN a Candidate or a Referrer reads an `HL` Message, THE service that owns the Thread SHALL present the author as the label `HL` only, and SHALL NOT include any individual HL_Admin identifier, name or email address in the Thread_Candidate_View or Thread_Referrer_View, or in any error response returned to that Candidate or Referrer (assumption A4).
5. WHEN an HL_Admin reads a Message, THE service that owns the Thread SHALL return the Author_Label together with the author's Account_Identifier in the Thread_Admin_View.
6. IF the author's Role cannot be a Participant of the Thread's kind (a Referrer on a Candidate_Thread, or a Candidate on a Referrer_Thread), THEN THE service that owns the Thread SHALL reject the request with a forbidden result, SHALL NOT persist a Message, Thread_Event or Candidate_Timeline entry, and SHALL leave the Thread unchanged.
7. FOR ALL Messages of a Thread, the Author_Label SHALL equal the label derived from the Role of the author recorded on the Message, and no Message SHALL change its Author_Label after creation, including when the author's Role or Account later changes (invariant property).

### Requirement 11: Message integrity and ordering

**User Story:** As HasoubLabs, I want messages stored exactly as written and never altered, so that the record of what was said stays trustworthy.

#### Acceptance Criteria

1. WHEN a Message is created, including the first Message of a Thread, THE service that owns a Thread SHALL store the Message body as submitted after removing only the leading and trailing characters that have the Unicode White_Space property, without altering any other character. This includes no Unicode normalization, no line-ending conversion, no removal or insertion of bidirectional control characters, and no change to Arabic, Hebrew or mixed-direction text.
2. FOR ALL valid Message bodies, creating a Message and then reading it, through the Thread_Admin_View, the Thread_Candidate_View or the Thread_Referrer_View and on any page or Message_Cursor request that returns it, SHALL return a body equal to the trimmed submitted body (round-trip property).
3. THE service that owns a Thread SHALL return every Message body and Thread_Subject as plain text, character for character as stored, and SHALL NOT strip, escape, rewrite, shorten or resolve any markup, link or URL contained in it.
4. THE service that owns a Thread SHALL NOT change a Thread_Anchor after creation, and IF a request attempts to change the Thread_Anchor of an existing Thread, THEN THE service that owns the Thread SHALL reject the request with an error result and SHALL leave the Thread_Anchor unchanged.
5. THE service that owns a Thread SHALL treat Messages, and in the Job_Service Thread_Events, as append-only through every API, such that no API changes or removes the body, Author_Label, author Account_Identifier, creation timestamp or position of an existing Message, or any field of an existing Thread_Event. The only removal path is Erasure under Requirement 18.
6. IF a request attempts to modify or remove a Message, or to modify or remove a Thread_Event, through any API, THEN THE service that owns the Thread SHALL reject the request with an error result indicating the operation is not supported, SHALL leave every Message and Thread_Event unchanged, and SHALL NOT append a Candidate_Timeline entry or Thread_Event for the attempt.
7. FOR ALL sequences of posts to one Thread, including concurrent posts, the returned Message order SHALL equal the order in which the posts were persisted, and the position of an existing Message in that order SHALL NOT change when later Messages are appended (order property).
8. WHEN a Message is created, THE service that owns a Thread SHALL assign the creation timestamp and the position in the Thread's Message order on the server, SHALL ignore any timestamp or position supplied in the request, and SHALL assign timestamps that do not decrease with increasing position.
9. WHEN a client retrieves a Thread's Messages page by page, or by successive Message_Cursor requests, while other posts are being persisted to that Thread, THE service that owns the Thread SHALL return each Message exactly once, in position order, with no Message skipped and no Message repeated across the pages and requests.
10. IF a Message body or Thread_Subject contains a NUL character (U+0000), THEN THE service that owns the Thread SHALL reject the request with a validation error identifying the field and SHALL NOT create a Thread or a Message.

### Requirement 12: Candidate timeline entries

**User Story:** As an HL Admin, I want thread activity on the candidate's timeline, so that I can see when conversations started and who replied without exposing message content.

#### Acceptance Criteria

1. WHEN a Candidate_Thread is created, THE Candidate_Service SHALL atomically persist the Thread and its first Message together with exactly one Candidate_Timeline entry of event type `Thread_Started`, carrying the Thread identifier, the Author_Label, the acting actor identifier and a timestamp equal to the creation timestamp of the first Message, and SHALL NOT persist a `Thread_Message_Posted` entry for that first Message.
2. WHEN a Message is appended to a Candidate_Thread, THE Candidate_Service SHALL atomically persist the Message together with exactly one Candidate_Timeline entry of event type `Thread_Message_Posted`, carrying the Thread identifier, the Author_Label, the acting actor identifier and a timestamp equal to the creation timestamp of that Message.
3. THE Candidate_Service SHALL NOT include any Message body or Thread_Subject in any Candidate_Timeline entry.
4. IF the Candidate_Timeline entry cannot be persisted for a thread start or a post, THEN THE Candidate_Service SHALL reject the action with an error result indicating a temporary failure and SHALL leave the Thread, its Messages and its Candidate_Timeline unchanged.
5. THE Candidate_Service SHALL place `Thread_Started` and `Thread_Message_Posted` on the Candidate-visible allow-list of `candidate-file-and-admin-notes` Requirement 4, and SHALL return each such entry to a Candidate with only its event type, Thread identifier, Author_Label and timestamp, without an actor identifier and without the HL_Admin's identity.
6. WHEN a Candidate requests the Candidate_Timeline, THE Candidate_Service SHALL return thread entries only for Threads attached to the Candidate's own Candidate_Record, and SHALL NOT return an entry for a Thread attached to any other Candidate_Record.
7. WHEN an HL_Admin posts in a Candidate_Thread, THE Candidate_Service SHALL make the resulting `Thread_Message_Posted` entry appear in the Candidate_Timeline of the Candidate_Record to which the Thread is attached, and SHALL return it to that Candidate under criterion 5 (PRD §17 A8).
8. THE Candidate_Service SHALL treat the entries added by this feature as append-only under `candidate-registration-and-review` Requirement 8, such that no API modifies or removes an existing thread entry.
9. THE Candidate_Service SHALL NOT append a Candidate_Timeline entry for the reading of a Thread.
10. IF a thread-start or post request is rejected under Requirement 1 criteria 6 to 9, Requirement 2 criteria 4 to 7 or Requirement 4, or is a resubmission that Requirement 2 criterion 8 resolves to an existing Message, THEN THE Candidate_Service SHALL NOT append a Candidate_Timeline entry.
11. FOR ALL Candidate_Threads, the number of `Thread_Started` and `Thread_Message_Posted` entries on the Candidate_Timeline that carry the Thread's identifier SHALL equal the number of Messages of that Thread, including after concurrent posts (count property).

### Requirement 13: Referrer thread activity log

**User Story:** As an HL Admin, I want every referrer-thread action recorded with who did it and when, so that referrer conversations are accountable like every other state change.

#### Acceptance Criteria

1. WHEN a Referrer_Thread is created, THE Job_Service SHALL atomically persist the Thread and its first Message together with exactly one Thread_Event of type `Thread_Started`, carrying the Thread identifier, the Author_Label of the first Message, the Account_Identifier of the acting author, and a timestamp equal to the creation timestamp of the first Message.
2. WHEN a Message is appended to a Referrer_Thread, THE Job_Service SHALL atomically persist the Message together with exactly one Thread_Event of type `Thread_Message_Posted`, carrying the Thread identifier, the Author_Label of the Message, the Account_Identifier of the acting author, and a timestamp equal to the creation timestamp of the Message.
3. THE Job_Service SHALL NOT include any Message body or Thread_Subject in a Thread_Event, and SHALL NOT include one in any Thread_Event response.
4. IF the Thread_Event cannot be persisted, THEN THE Job_Service SHALL roll back the Thread and Message persisted by the same action, SHALL reject the action with an error result indicating a temporary failure, and SHALL leave every existing Thread, Message and Thread_Event unchanged.
5. WHEN an HL_Admin requests the Thread_Events of an existing Referrer_Thread, THE Job_Service SHALL return them in ascending timestamp order with a stable tie-break by append order, in pages of at most 100 Thread_Events, with a way to retrieve every following page, and SHALL return an empty list with a success result when the Thread has no Thread_Events.
6. IF a request for Thread_Events is received through a Session whose Role is not `HL_Admin`, including a Referrer who owns the Thread's Thread_Anchor, THEN THE Job_Service SHALL reject it with a forbidden result and SHALL NOT return any Thread_Event.
7. THE Job_Service SHALL NOT write Referrer_Thread activity to the Job_Status_History, and SHALL NOT write it to the Candidate_Timeline or call Candidate_Service to do so.
8. IF a request for Thread_Events presents no authenticated Session, THEN THE Job_Service SHALL reject it with an unauthenticated result and SHALL NOT return any Thread_Event.
9. IF an HL_Admin requests the Thread_Events of a Referrer_Thread that does not exist, THEN THE Job_Service SHALL reject the request with a not-found result.
10. THE Job_Service SHALL NOT create a Thread_Event when a Participant reads a Thread or its Thread_Events, and WHEN a post is resubmitted with a Post_Key that Requirement 7 criterion 7 resolves to an existing Message, THE Job_Service SHALL NOT create a second Thread_Event.

### Requirement 14: Notification triggers and recipients

**User Story:** As a participant, I want an email when someone writes to me in a thread, so that I do not have to keep checking the platform.

#### Acceptance Criteria

1. WHEN a Message is committed in a Candidate_Thread authored by an HL_Admin, THE Candidate_Service SHALL treat the Candidate linked to the Thread's Candidate_Record as the only Notification_Recipient of that Message. A Thread's first Message counts as a committed Message.
2. WHEN a Message is committed in a Candidate_Thread authored by a Candidate, THE Candidate_Service SHALL treat each HL_Notification_Recipient as a Notification_Recipient of that Message and SHALL treat no other Account as one.
3. WHEN a Message is committed in a Referrer_Thread authored by an HL_Admin, THE Job_Service SHALL treat the Referrer who owns the Thread_Anchor as the only Notification_Recipient of that Message. For a Referral_Job anchor, that Referrer is the Account in `posted_by`. A Thread's first Message counts as a committed Message.
4. WHEN a Message is committed in a Referrer_Thread authored by a Referrer, THE Job_Service SHALL treat each HL_Notification_Recipient as a Notification_Recipient of that Message and SHALL treat no other Account as one.
5. WHEN a Message is committed, THE owning service SHALL exclude the Message's author from the Notification_Recipients of that Message.
6. WHEN a Message is committed by an HL_Admin, THE owning service SHALL exclude every other HL_Admin from the Notification_Recipients of that Message (assumption A5).
7. WHEN the owning service needs a Notification_Recipient's email address and Recipient_Locale, THE owning service SHALL resolve both through Identity_Service's published contract via a typed client in its `app/clients/` package, SHALL use the configured Identity_Service timeout, and SHALL NOT read Identity_Service's database.
8. WHEN a Message transaction has committed, THE owning service SHALL begin notification dispatch for that Message, and THE owning service SHALL NOT begin dispatch for a Message whose transaction was rolled back or never committed.
9. IF a Notification_Recipient's email address cannot be resolved because Identity_Service returns no deliverable address, returns an error, or does not respond within the configured timeout, THEN THE owning service SHALL NOT perform a Send_Attempt for that recipient, SHALL record a terminal `Failed` Delivery_State for that recipient and Message, and SHALL still process every other Notification_Recipient of the same Message.
10. IF resolving, queuing, sending or recording a notification fails, THEN THE owning service SHALL leave the committed Message, Thread_Event or Candidate_Timeline entry unchanged and SHALL return the same success result to the author as when notification succeeds.
11. THE Platform SHALL provide HL_Notification_Recipients through an additive Identity_Service contract that returns only the Account_Identifier, email address and Recipient_Locale of each Active HL_Admin and no other Account field, such that the Account_Identifier keys each recipient's Notification_State, and SHALL reject a call to that contract that lacks authenticated internal-caller credentials with an unauthenticated or forbidden result and no recipient data (assumption A5).
12. IF Identity_Service returns zero Active HL_Admin Accounts for a Message authored by a Candidate or a Referrer, THEN THE owning service SHALL send no notification for that Message, SHALL NOT report the post as failed to the author, and SHALL leave the Message committed.
13. IF the Candidate or Referrer who is the sole Notification_Recipient of an HL_Admin's Message has no Active Account, or the Candidate_Record linked to the Thread has been erased, THEN THE owning service SHALL send no notification for that Message and SHALL record no Send_Attempt for it.

### Requirement 15: Notification batching

**User Story:** As a participant, I want the first message to reach me promptly and later messages to be grouped, so that a busy conversation does not flood my inbox.

#### Acceptance Criteria

1. WHEN a Message is committed and the Notification_Recipient has no open Notification_Window for the Thread, THE owning service SHALL send one Immediate_Notification for that Message and SHALL open a Notification_Window of Window_Length for that Thread and recipient, starting at the time the Message was committed.
2. WHILE a Notification_Window is open for a Thread and a recipient, THE owning service SHALL record each further Message addressed to that recipient in the Notification_State and SHALL NOT send an email for it.
3. WHEN a Notification_Window ends and the Notification_State holds one or more collected Messages, THE owning service SHALL send exactly one Digest_Notification reporting the number of collected Messages, SHALL mark those Messages as reported whatever the resulting Delivery_State, and SHALL open a new Notification_Window of Window_Length.
4. WHEN a Notification_Window ends and the Notification_State holds no collected Messages, THE owning service SHALL close the window and SHALL send no email, such that the next Message addressed to that recipient in that Thread produces an Immediate_Notification.
5. THE owning service SHALL keep a separate Notification_State for each combination of Thread and Notification_Recipient, such that activity in one Thread never delays or merges with a notification for another Thread, and a window opened for one recipient never affects another recipient.
6. WHEN a Thread is created, THE owning service SHALL treat the first Message as a Message that has no open Notification_Window, such that it produces an Immediate_Notification.
7. THE owning service SHALL read Window_Length from configuration with a default of 30 minutes, and IF the configured value is not a whole number of minutes from 1 to 1440 inclusive, THEN THE owning service SHALL refuse to start and SHALL report an error identifying the setting name.
8. THE owning service SHALL determine every Notification_Window start and end from an injectable clock, such that batching is testable without waiting.
9. THE owning service SHALL persist the Notification_State durably, such that an open Notification_Window and its collected Messages survive a restart of the service.
10. WHEN a service starts and finds a Notification_Window whose end time has already passed, THE owning service SHALL dispatch the due Digest_Notification, or close the window if it holds no collected Messages, within 60 seconds of the service becoming ready.
11. THE owning service SHALL dispatch each due Digest_Notification within 60 seconds after its Notification_Window ends, without requiring any user request to trigger the dispatch.
12. THE owning service SHALL dispatch each due Digest_Notification at most once, including when two instances of the service run, such that a recipient never receives two Digest_Notifications for the same set of collected Messages.
13. FOR ALL sequences of Messages addressed to one recipient in one Thread, the sum of the Messages reported by the Immediate_Notifications and Digest_Notifications dispatched, whatever their Delivery_State, plus the Messages still collected in an open Notification_Window, SHALL equal the number of Messages addressed to that recipient (conservation property).
14. THE Candidate_Service and THE Job_Service SHALL each keep their own Notification_State and dispatch their own notifications, and neither SHALL call the other to do so.
15. WHEN two Messages addressed to the same recipient in the same Thread are committed concurrently while that recipient has no open Notification_Window, THE owning service SHALL send exactly one Immediate_Notification, and SHALL record the other Message as collected in the Notification_State of the Notification_Window that the first Message opened.
16. WHEN a Candidate_Record is erased under Erasure, THE Candidate_Service SHALL delete every Notification_State of that record's Candidate_Threads and SHALL send no Digest_Notification for them afterwards.
17. IF a Digest_Notification cannot be sent because the recipient's email address cannot be resolved or the Email_Sender_Interface reports a terminal `Failed` Delivery_State, THEN THE owning service SHALL NOT retry that digest beyond the Email_Capability's bounded retries, SHALL NOT report its collected Messages in any later notification, and SHALL open a new Notification_Window of Window_Length, consistent with Requirement 14 criterion 9 and Requirement 16 criterion 8.

### Requirement 16: Notification content, language and delivery

**User Story:** As a recipient, I want the notification in my language, telling me who wrote and where to read it, so that I can act without the email exposing the conversation.

#### Acceptance Criteria

1. THE owning service SHALL send every thread notification through the Email_Capability's Email_Sender_Interface and SHALL NOT call an email provider directly.
2. WHEN the owning service renders an Immediate_Notification or a Digest_Notification, THE owning service SHALL use the Template in the language given by the recipient's Recipient_Locale, SHALL use the Default_Locale `en` IF the Recipient_Locale is absent or not one of `en`, `ar` or `he`, and SHALL render Arabic and Hebrew Templates with right-to-left direction.
3. WHEN the owning service sends an Immediate_Notification, THE owning service SHALL include the Author_Label of the Message's author, the Thread_Subject and the Thread_Link, and SHALL NOT include the Message body.
4. WHEN the owning service sends a Digest_Notification, THE owning service SHALL include the number of collected Messages as a whole number of 1 or more, the Thread_Subject and the Thread_Link, and SHALL NOT include any Message body or any Author_Label.
5. THE owning service SHALL NOT include in any thread notification or Delivery_Record any Internal_Content, any HL_Admin's individual identity (name, email address or Account_Identifier) for a Candidate or Referrer recipient, or any content from a different Thread (assumption A3).
6. THE owning service SHALL derive each notification's Idempotency_Key from the Thread identifier, the recipient's Account_Identifier and the identifiers of the Messages it reports, such that a retried or duplicated trigger produces at most one recipient-visible email.
7. THE owning service SHALL build the Thread_Link from a configured Frontend base address documented in the service's `.env.example`, and SHALL NOT embed any internal service address in a notification.
8. WHEN a thread notification reaches a terminal Delivery_State of `Failed`, THE owning service SHALL leave the Notification_State consistent, such that the failed email is not re-sent except through a new trigger with a distinct Idempotency_Key.
9. WHERE the Local_Email_Sink is the active Email_Sender_Implementation, THE Platform SHALL record each thread notification so that a local test can inspect its recipient, Template, language and Delivery_State.
10. IF the Thread_Subject contains markup or control characters, THEN THE owning service SHALL render it in the notification as literal plain text, such that no recipient-visible markup, link or header is created from it.
11. IF the configured Frontend base address is absent or is not an absolute URL, THEN THE owning service SHALL refuse to start and SHALL report an error identifying the setting name.
12. THE owning service SHALL render the Thread_Subject in the email sent to the recipient under criteria 3 and 4, and SHALL NOT store the Thread_Subject or the rendered email body in the persisted Delivery_Record (consistent with Requirement 17 criterion 5).

### Requirement 17: Privacy invariants and exclusion from AI paths

**User Story:** As HasoubLabs, I want thread content kept away from candidates' internal records and from every AI input, so that conversations can never influence a search, a score or a model.

#### Acceptance Criteria

1. THE Candidate_Service SHALL NOT include any Message body or Thread_Subject in any payload sent to `ai-matching-service`, in any model client request, or in any other AI_Path.
2. THE Job_Service SHALL NOT include any Message body or Thread_Subject in any payload sent to `ai-matching-service`, in any model client request, or in any other AI_Path.
3. THE Candidate_Service and THE Job_Service SHALL NOT include any Message body or Thread_Subject in any response or asynchronous message of an endpoint or channel that an internal service, including `ai-matching-service` and `application-service`, is authorized to call or consume. An internal service is any caller other than a Frontend Session.
4. WHEN a Thread or Message is created, read or notified, THE Candidate_Service and THE Job_Service SHALL NOT make any call to `ai-matching-service`.
5. THE Candidate_Service and THE Job_Service SHALL NOT write any Message body or Thread_Subject to a log record, a metric, a timeline entry, a Thread_Event, a File_View_Audit_Log entry, a persisted Delivery_Record, an error report, or the detail of a validation or error response. This applies to every request outcome, including rejected requests. The email sent to the recipient contains the Thread_Subject under Requirement 16 criteria 3 and 4, but the persisted Delivery_Record does not.
6. THE Candidate_Service SHALL NOT include any Candidate_Thread data in a response returned to a Session whose Role is `Referrer`, and THE Job_Service SHALL NOT include any Referrer_Thread data in a response returned to a Session whose Role is `Candidate`. Each rejected request SHALL return the forbidden result defined in Requirement 4 criterion 2 or Requirement 9 criterion 2.
7. THE Candidate_Service SHALL NOT include any Internal_Content in any Thread-related response returned to a Session whose Role is `Candidate`, including the Thread_Candidate_View and the Threads section of the Candidate_File_Self.
8. FOR ALL Message bodies and Thread_Subjects of 1 to 5000 and 1 to 200 characters respectively, with arbitrary text including Arabic, Hebrew, markup and control characters, no request captured on any outbound client of the Candidate_Service or the Job_Service other than the Email_Sender_Interface, and no response or asynchronous message reachable by an internal service under criterion 3, SHALL contain that text as a substring after decoding (invariant property).
9. THE Candidate_Service and THE Job_Service SHALL each provide an automated test that enumerates every outbound client call and every internal-service endpoint and channel of that service, and asserts criteria 1 to 4 against a Message body and a Thread_Subject that each carry a unique marker string. The test SHALL fail if a newly added outbound client or internal endpoint is not covered by the enumeration.
10. FOR ALL Candidate_Threads with arbitrary Message text, no response returned to a Session whose Role is `Candidate` SHALL contain an Admin_Note body (invariant property).
11. THE Candidate_Service and THE Job_Service SHALL NOT store any Message body or Thread_Subject in an embedding, a vector index, a retrieval index or a search index, or in any store read by `ai-matching-service`.

### Requirement 18: Erasure of thread data

**User Story:** As a Candidate, I want my conversations erased when HasoubLabs fulfils my deletion request, so that none of my words remain on the platform.

#### Acceptance Criteria

1. WHEN an HL_Admin fulfils a Deletion_Request, THE Candidate_Service SHALL include in the local part of Erasure every Thread, every Thread_Subject, every Message (body, author Account_Identifier and Author_Label) and every Notification_State (for the Candidate and for each HL_Notification_Recipient) of the Candidate_Record's Candidate_Threads, so that after Erasure completes none of these records remains in Candidate_Service storage.
2. WHEN Erasure completes, THE Candidate_Service SHALL return a not-found result for every request that addresses a Candidate_Thread of the erased Candidate_Record, whether from an HL_Admin or a Candidate, and SHALL return no Thread_Subject, Message body or Thread summary of that Candidate_Record from any endpoint, including the Candidate_File_Admin and the Candidate_File_Self.
3. WHEN Erasure completes, THE Candidate_Service SHALL close every open Notification_Window of the erased Candidate_Record, discard its collected Messages, and SHALL send no Immediate_Notification or Digest_Notification for that Candidate_Record after the Erasure transaction commits, including a Digest_Notification whose window end had already passed but which had not yet been sent.
4. THE Candidate_Service SHALL retain no Thread_Subject, Message body, Message author Account_Identifier or Message author email address in the Erasure_Tombstone.
5. THE Candidate_Service SHALL perform the thread part of Erasure in the same atomic local Erasure transaction as the rest of the local data, such that either all of it is erased or none is.
6. THE Candidate_Service SHALL make the thread part of Erasure idempotent, such that repeating a fulfil or retry, including for a Candidate_Record with no Candidate_Thread, produces the same final state and a success result.
7. THE Candidate_Service SHALL keep the `Thread_Started` and `Thread_Message_Posted` timeline entries after Erasure only with their free-text and personal content removed, under `candidate-file-and-admin-notes` Requirement 13 criterion 4, such that each retained entry carries no Thread_Subject, no Message body and no Account_Identifier of the Candidate.
8. THE Candidate_Service SHALL NOT call the Job_Service for Erasure, because no Candidate data exists in Referrer_Threads, and Erasure SHALL leave every Referrer_Thread, Message and Thread_Event of the Job_Service unchanged.
9. IF the thread part of Erasure fails, THEN THE Candidate_Service SHALL roll back the whole local Erasure transaction, SHALL return an error result indicating a temporary failure to the HL_Admin, and SHALL leave every Thread, Message and Notification_State of the Candidate_Record unchanged and retryable.
10. IF a post or a thread-start request for a Candidate_Record is received while that Candidate_Record's Erasure transaction is in progress, THEN THE Candidate_Service SHALL either complete the request before the Erasure commits, in which case Erasure removes the resulting Thread or Message, or reject it with a not-found result, and SHALL leave no Thread, Message or Notification_State of that Candidate_Record after Erasure completes.

### Requirement 19: Service boundaries and cross-service contracts

**User Story:** As an engineer, I want thread data to stay inside the services that own its domain, so that service boundaries hold and no new service is needed.

#### Acceptance Criteria

1. THE Platform SHALL implement Candidate_Threads, their Messages, Candidate_Timeline entries and Notification_State within the Candidate_Service, and Referrer_Threads, their Messages, Thread_Events and Notification_State within the Job_Service, and SHALL NOT introduce a new microservice.
2. THE Candidate_Service SHALL NOT read or write the Job_Service database or schema, and THE Job_Service SHALL NOT read or write the Candidate_Service database or schema, through any connection, credential or query.
3. THE Candidate_Service and THE Job_Service SHALL NOT import each other's models, repositories, business logic or internal schemas, and SHALL NOT place any Thread, Message, Notification_State or Thread_Event entity in `backend/shared/`.
4. THE Candidate_Service SHALL NOT call the Job_Service, and THE Job_Service SHALL NOT call the Candidate_Service, for any thread operation, including notification, timeline or activity-log writes, Erasure, and any synchronous or asynchronous message exchange.
5. THE Candidate_Service and THE Job_Service SHALL perform every call to Identity_Service through a typed client in their own `app/clients/` package consuming Identity_Service's published contract, and SHALL NOT place an Identity_Service call in a router or in business logic outside that client.
6. THE Identity_Service SHALL publish the additive contract for HL_Notification_Recipients defined in Requirement 14 criterion 11, under its existing internal-caller credential rules, returning for each Active HL_Admin only the Account_Identifier, email address and Recipient_Locale, and SHALL return no password, Role-change or account-state data through it.
7. WHERE the Job_Service needs a Referrer's email address and Recipient_Locale, THE Job_Service SHALL obtain only those two values through the existing Identity_Service internal contact contract, and SHALL NOT store them beyond the lifetime of the notification they are used for.
8. THE Candidate_Service and THE Job_Service SHALL each record their schema changes only in their own Alembic migration history, with one revision per task that changes that service's schema, such that applying either service's migrations alone to an empty database succeeds without the other service's database present.
9. THE Candidate_Service and THE Job_Service SHALL NOT expose any internal service address in any response body, error body or response header returned to the Frontend, or in any notification email.
10. THE Candidate_Service and THE Job_Service SHALL obtain Identity_Service's address, the internal credential, the Identity_Service request timeout, Window_Length and the Frontend base address from configuration, and SHALL document every new setting in their `.env.example` with a placeholder value and no real credential.
11. IF a required setting for this feature is missing, empty or invalid (an address that is not an absolute URL, a timeout or Window_Length that is not a positive whole number), THEN THE owning service SHALL refuse to start, SHALL report an error identifying the setting name without printing the setting's value, and SHALL leave existing Thread and Message data unchanged.
12. THE Platform SHALL keep the Candidate_Service and the Job_Service independently buildable, migratable and deployable, such that each service's lint, type-check and test commands pass while the other service is not running and its code is not present on the import path.
13. IF a request for the HL_Notification_Recipients contract or the Referrer contact contract is received without a valid internal credential, or through a Session of any Role, THEN THE Identity_Service SHALL reject it with an unauthenticated or forbidden result and SHALL return no Account_Identifier, email address or Recipient_Locale.
14. THE Identity_Service SHALL keep the request and response behavior of every contract that existed before this feature unchanged when the HL_Notification_Recipients contract is added.
15. THE Candidate_Service and THE Job_Service SHALL each provide an automated test that fails if the service imports another service's code, references another service's database, or calls Identity_Service outside its `app/clients/` package, and a contract test that checks its typed Identity_Service client against the published contract of criteria 6 and 7.

### Requirement 20: API behavior and contract

**User Story:** As a frontend engineer, I want a predictable published API for threads, so that pages can be built against each service's contract.

#### Acceptance Criteria

1. THE Candidate_Service and THE Job_Service SHALL each publish every thread endpoint they own in their OpenAPI contract, with separate request and response schemas for each role-specific view (Thread_Admin_View, Thread_Candidate_View, Thread_Referrer_View), and with the success result and every error result of Requirements 1 to 13 documented for each endpoint.
2. WHEN a Thread or a Message is created, THE Candidate_Service and THE Job_Service SHALL return a created result whose body is the created resource, including its identifier, Author_Label and creation timestamp.
3. IF a request input is rejected for validation, THEN THE Candidate_Service and THE Job_Service SHALL return a validation error that identifies each offending field by name, and SHALL NOT create or change any Thread, Message, Thread_Event, Candidate_Timeline entry or Notification_State.
4. IF a request presents no valid Session, THEN THE Candidate_Service and THE Job_Service SHALL return an unauthenticated result, and SHALL NOT evaluate any forbidden, not-found or validation condition before it.
5. IF a request presents a valid Session whose Role is outside the permitted set of the endpoint, THEN THE Candidate_Service and THE Job_Service SHALL return a forbidden result, and SHALL NOT evaluate any not-found or validation condition for an object before it.
6. IF a Candidate or a Referrer addresses a Thread, a Referral_Job or any other object by identifier and the object does not exist or belongs to another Account, THEN THE Candidate_Service and THE Job_Service SHALL return the same not-found result in both cases, with an identical response body shape, such that the response does not reveal whether the object exists.
7. WHEN a request lists Threads or Messages, THE Candidate_Service and THE Job_Service SHALL return at most the requested page size, where the page size is a whole number from 1 to 100 and defaults to 50 when not supplied, together with a documented value for requesting the next page, and SHALL omit that value on the last page.
8. WHEN a request supplies a Message_Cursor that identifies the newest Message of the Thread, THE Candidate_Service and THE Job_Service SHALL return an empty list with a success result.
9. THE Candidate_Service and THE Job_Service SHALL return every error, including the dependency-unavailable result of Requirement 4 criterion 11 and Requirement 9 criterion 11, in the existing error-envelope shape used by their other endpoints, identifying the error category, and SHALL NOT include any Message body or Thread_Subject in it.
10. THE Candidate_Service and THE Job_Service SHALL provide no WebSocket or server-push endpoint for threads.
11. IF a list request supplies a page size that is not a whole number from 1 to 100, or a next-page value that is malformed or belongs to a different request, THEN THE Candidate_Service and THE Job_Service SHALL return a validation error identifying the offending parameter and SHALL return no items.
12. WHEN a client requests every page of a Message list in sequence while no new Message is posted, THE Candidate_Service and THE Job_Service SHALL return each Message exactly once, in the order defined by Requirement 2 criterion 3, with no Message omitted or repeated across pages.
13. WHERE a request carries a Post_Key, THE Candidate_Service and THE Job_Service SHALL accept a Post_Key of 1 to 64 characters after trimming leading and trailing whitespace, and IF the Post_Key after trimming has length 0 or more than 64 characters, THEN THE Candidate_Service and THE Job_Service SHALL return a validation error identifying the Post_Key field and SHALL NOT append a Message (consistent with Requirement 2 criterion 11).
14. IF a request has a valid Session with a permitted Role and addresses an object by identifier that does not exist or belongs to another Account, THEN THE Candidate_Service and THE Job_Service SHALL return the not-found result before evaluating validation of the request body, such that the result does not depend on the body.

### Requirement 21: Frontend for Candidates

**User Story:** As a Candidate, I want to talk to HL from my own file in my own language, so that I can ask questions and follow up without leaving the platform.

#### Acceptance Criteria

1. THE Frontend SHALL provide a Threads section on the Candidate's own file page that lists the Candidate's Candidate_Threads, ordered as defined in Requirement 3 criterion 1, showing for each Thread its Thread_Subject, last-Message time and Message count. WHERE the Candidate has no Candidate_Thread, THE Frontend SHALL show a localized empty state with an action that opens the new-Thread form.
2. WHEN a Candidate opens a Thread, THE Frontend SHALL display its Messages in the order defined in Requirement 2 criterion 3, each with its localized Author_Label (`HL` or `Candidate`) and its timestamp, and SHALL load every following page of at most 100 Messages until all Messages of the Thread are displayed.
3. THE Frontend SHALL provide a form to start a Thread with a Thread_Subject and a first Message, and a form to reply. Both forms SHALL validate after trimming leading and trailing whitespace, before any request is sent: a Thread_Subject of 1 to 200 characters and a Message body of 1 to 5000 characters. IF a value fails validation, THEN THE Frontend SHALL show a localized message beside the offending field and SHALL NOT send a request.
4. WHILE a post request is in flight, THE Frontend SHALL disable the send action until the Platform returns a result or the request fails, such that one user action sends one Message. WHEN the user resends unchanged text after a failed post, THE Frontend SHALL reuse the Post_Key of the failed attempt.
5. WHEN a Thread is open, THE Frontend SHALL request the Messages after the last known Message_Cursor once every Poll_Interval, starting one Poll_Interval after the previous request completes, and SHALL append only Messages not yet displayed.
6. WHEN a Thread is closed or the Frontend navigates away from it, THE Frontend SHALL send no further poll request for that Thread, and SHALL cancel any poll request still in flight.
7. WHEN the Platform rejects a request, THE Frontend SHALL display a localized message identifying the reason (a field validation failure, a forbidden result, a not-found result or a temporary failure) and SHALL keep the text the user entered in the form.
8. WHILE a Scheduling_Request of the Candidate is `Unresolved`, THE Frontend SHALL show a localized prompt on the scheduling view with an action that opens the new-Thread form with empty fields (assumption A10). THE Frontend SHALL NOT create a Message or a Thread without a Candidate submitting the form.
9. THE Frontend SHALL display no administrative control, no HL_Admin identity, no admin notes and no Referrer_Thread to a Candidate, and SHALL identify the author of an `HL` Message only by its localized Author_Label.
10. IF a poll request or a Thread list request fails, THEN THE Frontend SHALL keep every Message and Thread already displayed, SHALL show a localized notice that updates could not be loaded, and SHALL retry at the next Poll_Interval without a user action.
11. WHEN the Platform returns a created result for a post, THE Frontend SHALL display the created Message in its position in the Thread, clear the form's fields and re-enable the send action. WHEN the Platform returns a created result for a Thread start, THE Frontend SHALL open the new Thread and show it in the Threads section.
12. IF the Platform returns a not-found result for the Candidate's thread list because the Candidate has no Candidate_Record, THEN THE Frontend SHALL show a localized message that threads are not available yet and SHALL NOT show the new-Thread form.

### Requirement 22: Frontend for HL Admins

**User Story:** As an HL Admin, I want to read and answer every conversation from the object it belongs to, so that I can drive each candidate's and referrer's journey from one place.

#### Acceptance Criteria

1. THE Frontend SHALL provide a Threads panel on the HL_Admin candidate file page that lists every Candidate_Thread of the displayed Candidate_Record, showing for each Thread its Thread_Subject, last-Message time and Message count in the order returned by Candidate_Service (last-Message timestamp descending). Selecting a Thread in the list SHALL open that Thread.
2. THE Frontend SHALL provide an HL_Admin action to start a Candidate_Thread from any candidate file, with a Thread_Subject and a first Message. The form SHALL validate the Thread_Subject (1 to 200 characters) and the first Message body (1 to 5000 characters), both after trimming leading and trailing whitespace, before any request is sent. After the Platform confirms creation, the new Thread SHALL appear in the Threads panel and open without a page reload.
3. THE Frontend SHALL provide a Threads panel on the HL_Admin view of a Referral_Job and on the HL_Admin view of a Referrer Account, listing every Referrer_Thread attached to it with the fields and order defined in criterion 1, and offering an action to start one with the validation and post-creation behavior of criterion 2. The Frontend SHALL NOT offer the start action on an HL_Posted_Job.
4. WHEN an HL_Admin opens a Thread, THE Frontend SHALL display each Message in the order returned by the Platform with its localized Author_Label and timestamp. For a Message labelled `HL`, THE Frontend SHALL also display the author Account_Identifier of the HL_Admin who wrote it, exactly as returned in the Thread_Admin_View. THE Frontend SHALL load every following page of Messages (pages of at most 100) when the HL_Admin scrolls to or requests the end of the loaded Messages.
5. WHILE the reply form or the start form of a Candidate_Thread is displayed, THE Frontend SHALL display a localized notice beside it stating that the Candidate can read every Message in the Thread and that admin notes are not part of the Thread. THE Frontend SHALL NOT display this notice on Referrer_Thread forms.
6. WHILE an HL_Admin Thread view is open, THE Frontend SHALL apply the behavior of Requirement 21 criteria 4 to 7 to it: disabling the send action while a post request is in flight; requesting Messages after the last known Message_Cursor every Poll_Interval and appending only Messages not yet displayed; stopping the polling when the Thread is closed or the HL_Admin navigates away; and, when the Platform rejects a request, displaying a localized message that identifies the reason and keeping the text the HL_Admin entered.
7. WHILE the Session's Role is not `HL_Admin`, THE Frontend SHALL NOT render the panels, start actions or reply forms of this requirement. THE Frontend SHALL rely on the Platform's server-side authorization for enforcement and SHALL NOT treat the UI restriction as a security control.
8. WHEN the Frontend loads a Threads panel or a Message list, THE Frontend SHALL show a localized loading state until the response arrives. IF the response contains no Threads, THEN THE Frontend SHALL show a localized empty state with the start action available. IF the request fails, THEN THE Frontend SHALL show a localized error state with a retry action, and SHALL keep any Messages already displayed.
9. IF the Platform returns a temporary-failure result because the HL_Admin's thread read could not be audited, or a dependency-unavailable result, THEN THE Frontend SHALL display a localized message stating that the Thread could not be loaded and offering a retry action, and SHALL NOT display any Message from that response. IF the Platform returns a not-found result for a post (for example because the Candidate_Record has been erased), THEN THE Frontend SHALL display a localized message stating that the Thread is no longer available, SHALL disable the send action for that Thread, and SHALL keep the text the HL_Admin entered.

### Requirement 23: Frontend for Referrers

**User Story:** As a Referrer, I want to contact HL about my jobs and my account, so that I get answers without being able to reach candidates.

#### Acceptance Criteria

1. THE Frontend SHALL provide, on the Referrer's own referral job page, a Threads section that lists the Referrer_Threads attached to that Referral_Job by Thread_Subject, last-Message time and Message count, ordered as returned by the Job_Service (last-Message timestamp descending), and offers an action to start one with a Thread_Subject and a first Message.
2. THE Frontend SHALL provide a Referrer page, reachable from the Referrer's navigation, that lists the Referrer_Threads attached to the Referrer's own Account by Thread_Subject, last-Message time and Message count, in the same order, and offers an action to start one with HL, with a Thread_Subject and a first Message.
3. WHEN a Referrer opens a Thread, THE Frontend SHALL display its Messages in the order returned by the Job_Service, each with its localized Author_Label (`HL` or `Referrer`) and timestamp, and SHALL display no individual HL_Admin identifier.
4. THE Frontend SHALL apply the polling, in-flight and error behavior of Requirement 21 criteria 4 to 7 to the Referrer Thread views, including the Poll_Interval of Requirement 24 criterion 7, the 200-character Thread_Subject and 5000-character Message body validation applied before any request is sent, and the stop of polling when the Thread is closed or the Frontend navigates away.
5. WHILE a Referrer's Approval_State is not `Approved`, THE Frontend SHALL show the Referrer's existing Threads and Messages, SHALL show a localized message that new Messages cannot be sent until approval, and SHALL NOT render the start action, the reply form or the send action.
6. THE Frontend SHALL display no Candidate data, no Candidate_Thread, no Candidate_Record identifier and no control to address a Candidate or another Referrer from a Referrer Thread view.
7. WHEN the Job_Service returns an empty list of Referrer_Threads for the referral job page or the Referrer page, THE Frontend SHALL display a localized empty state, and SHALL display the start action only if the Referrer's Approval_State is `Approved`.
8. IF the Platform rejects a Referrer's start or post request with a forbidden result because the Referrer's Approval_State is not `Approved`, THEN THE Frontend SHALL show the localized message of criterion 5 in place of the send action, SHALL keep the text the Referrer entered, and SHALL NOT show the not-authorized view of Requirement 24 criterion 6.

### Requirement 24: Frontend localization, direction and routing

**User Story:** As a user, I want thread screens in English, Arabic or Hebrew with the right layout, so that I can use them in my own language and script.

#### Acceptance Criteria

1. THE Frontend SHALL render every user-facing string in this feature through i18n keys with English, Arabic and Hebrew entries, including the Author_Labels, empty states, validation messages, error messages, the not-authorized view text and the Requirement 21 criterion 8 prompt, and SHALL NOT hard-code any display string. IF an i18n key has no entry in the active language, THEN THE Frontend SHALL display the English entry and SHALL NOT display the raw key.
2. WHILE the active language is Arabic or Hebrew, THE Frontend SHALL set the document direction to right-to-left, and WHILE the active language is English, THE Frontend SHALL set it to left-to-right, on every Thread screen including the thread list, the Message list, the start form and the reply form. In right-to-left, the Frontend SHALL mirror the reading order and alignment of these screens, and no text or control SHALL be clipped or overlap at a viewport width of 320 CSS pixels.
3. THE Frontend SHALL give each Message body and each Thread_Subject a text direction determined from its own content, independent of the active language, such that Arabic, Hebrew and English Messages mixed in one Thread are each aligned and ordered according to their own script. THE Frontend SHALL keep the Author_Label and timestamp of each Message in the direction of the active language.
4. THE Frontend SHALL render every timestamp in the active language's date and time conventions, in the time zone of the user's browser. A given timestamp SHALL render identically on every Thread screen in the same language.
5. WHEN the Frontend receives an unauthenticated result, THE Frontend SHALL clear the Session, redirect to sign-in, and stop any polling for the open Thread.
6. WHEN the Frontend receives a forbidden result, THE Frontend SHALL show the not-authorized view, SHALL NOT clear the Session, SHALL NOT display any Thread or Message data, and SHALL stop any polling for the open Thread (except the approval case of Requirement 23 criterion 8).
7. THE Frontend SHALL read the Poll_Interval from a `VITE_`-prefixed setting expressed in whole seconds and documented in the Frontend's environment example, with a default of 15 seconds. IF the setting is absent, is not a whole number, or is outside the range 5 to 300 seconds, THEN THE Frontend SHALL use 15 seconds.
8. THE Frontend SHALL NOT use a WebSocket, server-sent events or any other push channel for Thread updates.
9. THE Frontend SHALL show the Thread_Subject and Message bodies as plain text, such that markup in a body is displayed as written and is not executed, and such that line breaks in a body are preserved.
10. THE Frontend SHALL provide a stable route for each Thread screen of each role, such that a Thread_Link from a notification email opens the addressed Thread when the user is signed in with a Role that is a Participant of it.
11. WHEN a user without a Session opens a Thread_Link, THE Frontend SHALL redirect to sign-in and, after successful sign-in, SHALL open the addressed Thread, unless the signed-in Role is not a Participant of it, in which case criterion 6 applies.
12. IF a Thread route addresses a Thread that the Platform reports as not found, THEN THE Frontend SHALL show a localized not-found view that does not reveal whether the Thread exists, and SHALL NOT display any Thread data.

### Requirement 25: Local-first operation and test coverage

**User Story:** As an engineer, I want the feature to run and be tested entirely on the local stack, so that the flows are demonstrable without an AWS account.

#### Acceptance Criteria

1. THE Platform SHALL run every behavior in Requirements 1 to 24, including notification dispatch and Digest_Notification dispatch, against local Docker Compose Postgres and the Local_Email_Sink, without any AWS account, AWS credential or AWS resource.
2. THE Platform SHALL provision no AWS resource and use no SQS queue as part of this feature.
3. THE Candidate_Service and THE Job_Service SHALL each provide automated tests for the authorization matrix of Requirements 4 and 9, with one case for every combination of operation and acting identity, and each case SHALL assert both the result category (success, forbidden, unauthenticated or not-found) and that no Thread or Message data is returned on a rejection. The acting identities are: an HL_Admin; the owning Candidate (Candidate_Service) or owning Approved Referrer (Job_Service); a Candidate or Referrer who does not own the Thread_Anchor; a Session with the Role of the other service's participant (a Referrer for Candidate_Service, a Candidate for Job_Service); a Session with an unrecognized Role; and no Session. The operations are start, post, list, read, and, for Job_Service, read Thread_Events. In addition, each service SHALL test that an operation is rejected when only the router-level Role check or only the service-layer rule is satisfied.
4. THE Candidate_Service and THE Job_Service SHALL each provide automated tests for the batching rule of Requirements 15 and 16, driven by an injectable clock and with no real waiting, covering: the first Message sending one Immediate_Notification; further Messages inside the window being collected with no email; one Digest_Notification at window end reporting the collected count; a window that ends empty closing with no email; a restart with an already-due window dispatching its digest; no duplicate Digest_Notification when two instances are active or a dispatch is repeated; separate Notification_State per Thread and per recipient; an invalid Window_Length (zero, negative, non-integer) causing a refusal to start with the setting name reported; and the conservation property of Requirement 15 criterion 13 over generated Message sequences.
5. THE Candidate_Service SHALL provide an automated test that no response returned to a Candidate in any Thread-related operation contains an Admin_Note body, and automated tests for the Erasure of thread data covering: Thread_Subjects, Message bodies and Notification_State removed; open Notification_Windows cancelled with no email sent afterwards; no thread content in the Erasure_Tombstone; and a repeated fulfil producing the same final state with no error.
6. THE Platform SHALL provide an end-to-end test of the PRD §17 A8 flow, run against the local stack, that asserts in order: an HL_Admin starts a Thread on a Candidate_Record; the Local_Email_Sink holds one Immediate_Notification addressed to the Candidate, in the Candidate's Recipient_Locale, containing the Thread_Link and no Message body; the Candidate replies in that Thread; the reply appears as a `Thread_Message_Posted` entry on the Candidate's own Candidate_Timeline with no actor identifier; and the reply appears in the HL_Admin's Thread_Admin_View labelled `Candidate`.
7. THE Platform SHALL provide an end-to-end test, run against the local stack, that asserts in order: an Approved Referrer starts a Thread on their own Referral_Job; the Local_Email_Sink holds one notification for each Active HL_Admin; an HL_Admin replies; the Local_Email_Sink holds one notification addressed to that Referrer; and every Referrer_Thread operation attempted through a Candidate Session is rejected with a forbidden result and returns no Thread or Message data.
8. THE Frontend SHALL have component tests for: the thread list (empty, populated and ordered by last-Message timestamp descending); the Message list with Arabic, Hebrew, English and mixed-direction bodies, including a body containing markup that is displayed as written; reply-form validation (an empty or whitespace-only body and a body over 5000 characters are rejected with a visible field error and no request is sent); the polling behavior (a request for Messages after the Message_Cursor each Poll_Interval, using fake timers, with new Messages appended and polling stopped when the thread view is closed); and the RTL layout (`dir` is `rtl` for Arabic and Hebrew and `ltr` for English).
9. THE Platform SHALL run the unit and contract tests required by this requirement with no AWS credentials and with no peer service running, using test doubles for the typed clients of Identity_Service.
10. IF the database connection setting is unset, THEN THE Candidate_Service and THE Job_Service SHALL skip the tests that need a database, SHALL report them as skipped, and SHALL still run and pass every test that does not need a database.
11. THE Candidate_Service, THE Job_Service and THE Frontend SHALL each pass their configured lint, format-check, type-check and test checks with this feature's tests included, with no test marked as expected-to-fail or disabled.

## Assumptions

- **A1. Batching mechanics are new.** The `transactional-email` spec deferred the
  digest primitive, and the shared email package has none. This spec specifies
  the rule and requires the owning services to build it on the single-send path.
  Whether the reusable timing mechanics live in `backend/shared/` (technical
  code only) or in each service is a design decision. The notification policy
  itself stays in the owning services.
- **A2. Multiple threads per anchor, each with a subject.** PRD §10 says HL "can
  start a thread" and the §6 matrix lists "start a thread" as an action, so a
  Thread is something that is started and named. A Thread_Subject of 1 to 200
  characters and a Message body of 1 to 5000 characters follow the limits that
  `candidate-file-and-admin-notes` uses for notes.
- **A3. Emails carry no Message body.** A notification states who wrote, the
  Thread_Subject, a link and, for a digest, a count. This avoids copying
  conversation text into email and Delivery_Records.
- **A4. HL authorship is anonymous to non-HL participants.** PRD §10 says posts
  are "labeled as HL". A Candidate or Referrer sees `HL`, not an individual
  admin. HL_Admins see the individual author.
- **A5. HL recipients.** "HL" is a group. Every Candidate or Referrer Message
  notifies each Active HL_Admin, resolved through an additive Identity_Service
  contract. An HL_Admin's own Message does not notify other admins.
- **A6. Referrer standing.** A Referrer who is not `Approved` can read existing
  Threads but cannot start or post, reusing the standing check of
  `referrers-and-jobs`.
- **A7. No lifecycle restriction.** Candidate_Threads work in every
  Lifecycle_State until Erasure.
- **A8. No Job_Status restriction.** Referrer_Threads work on Open, Paused and
  Closed Referral_Jobs alike.
- **A9. New View_Type `threads`.** HL reads of Candidate_Thread Messages are
  audited in the File_View_Audit_Log. This extends the View_Type values that
  `candidate-file-and-admin-notes` defines.
- **A10. Unresolved scheduling.** The fallback to a thread after a failed
  counter-proposal (PRD §9, spec 5) is a prompt in the Frontend. No automatic
  Message is created.
- **A11. Window rule.** After a Digest_Notification a new Notification_Window
  opens, so a continuous conversation yields one email per Window_Length at
  most. "First message" means the first Message after a quiet period (a window
  that closed empty, or no window), not the first Message ever in the Thread.
- **A12. Polling default.** The Poll_Interval default of 15 seconds is a
  starting value. The PRD says polling serves and names no interval.

## Open Questions

1. **HL recipients (A5).** Should every Active HL_Admin get an email, or should
   notifications go to one shared HL mailbox, or to an assigned admin? The
   Platform has no "assigned admin" concept today.
2. **Attachable objects.** PRD D-2 lists "referral" as an attachable object in
   addition to candidate file and job. Version 1 here has no thread on an
   Application. Is a thread on an Application needed, and which service would
   own it?
3. **Account-attached Referrer_Thread.** PRD §10 says Referrer ↔ HL threads attach
   to "the referrer's job or account". The roadmap names only job threads for
   `job-service`. This spec assumes `job-service` also holds the account-level
   Referrer_Thread, keyed by the opaque Account_Identifier. Confirm the owner.
4. **Pending referrers (A6).** A newly registered Referrer awaiting approval
   cannot contact HL in a thread under this spec. Should a Referrer in
   `Pending_Approval` be allowed to start an account thread?
5. **Declined candidates (A7).** May a Declined Candidate keep posting in
   threads, or should posting stop at decline while HL can still write?
6. **Single or multiple threads (A2).** Is one ongoing thread per candidate file
   enough, with no Thread_Subject?
7. **Digest definition (A11).** Is the digest one email per 30 minutes per Thread
   and recipient while activity continues, as written, or one email after the
   first quiet period only?
8. **Email content (A3).** Is a message-body-free email acceptable, or should
   the email carry a short excerpt?
9. **Unresolved scheduling (A10).** Should an Unresolved Scheduling_Request
   automatically open a Thread with a system-labelled first Message? That would
   need a fourth Author_Label.
10. **Audit of thread reads (A9).** Should HL reads of threads be written to the
    File_View_Audit_Log with a new `threads` View_Type?
11. **Dashboard signals.** Spec 11 may want "threads awaiting an HL reply".
    Should this spec publish a last-Message-author field for that, or should
    spec 11 add it?
12. **Abuse limits.** No rate limit or maximum number of Threads is specified.
    Is one needed in version 1?
13. **Retention.** Referrer_Threads have no deletion or retention rule because
    no Referrer deletion flow exists yet. Confirm that none is needed now.
