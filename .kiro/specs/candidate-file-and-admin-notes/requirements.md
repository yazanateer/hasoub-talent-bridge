# Requirements Document

**Status:** approved (2026-11-08)

## Introduction

This feature delivers the candidate file for Hasoub Talent Bridge (roadmap
spec 6). It gives HasoubLabs (HL) admins one complete, living file per
candidate, gives each Candidate a restricted view of their own file, adds
two-tier admin notes, records who viewed which candidate file, and lets a
Candidate request deletion of their data. It builds on
`candidate-registration-and-review` (spec 2: Candidate_Record, lifecycle,
append-only Candidate_Timeline) and `cv-upload-and-parsing` (spec 4: CV
metadata and Confirmed_CV_Facts), and it uses the identity contract
established by `auth-and-roles` (spec 1).

`candidate-service` owns this feature end to end: the candidate file
aggregate, the admin notes, the file view audit log, the deletion workflow and
the timeline entries it adds. No new microservice is introduced. Where the
file shows CV information, it reads the CV metadata and Confirmed_CV_Facts
that `candidate-service` already owns under spec 4 and reuses the existing
spec 4 contracts; it does not re-parse, re-extract or duplicate them.
`ai-matching-service` is involved in two narrow ways only: it is asked, through
its published contract, to erase AI-derived artifacts when a Candidate is
erased, and it may read AI-usable notes through a dedicated internal contract
defined here (consumption by search and scoring belongs to `matching-and-scoring`,
spec 10).

The visibility rule (PRD §5.1) is non-negotiable and enforced server-side: a
Candidate never receives admin notes, the one-on-one write-up, or any internal
assessment in any response payload. Role-restricted responses are separate
schemas, never one schema with fields blanked out. Admin notes come in two
tiers (PRD §5.3): an AI-usable internal note, which later matching and search
may use, and a human-only note, which is excluded from every AI prompt,
embedding, retrieval and matching input by architecture, not by prompt
wording. This spec preserves that invariant and makes it testable.

The file view audit log records every HL_Admin view of a candidate file.
Deletion on request lets a Candidate ask for their data to be erased; HL
fulfils the request, and the erasure covers `candidate-service` data, stored
CV files, and AI-derived artifacts held by `ai-matching-service`. All
user-facing screens are provided in English, Arabic and Hebrew with RTL
support. Everything runs locally against Docker Compose Postgres and the local
implementations of the existing interfaces; this spec provisions no AWS
resource.

### Scope boundaries

In scope:

- The complete candidate file view for HL_Admins, composed of the profile,
  lifecycle state, CV information (CV versions, Parse_Status, current
  Confirmed_CV_Facts, Original_File access), the decline message, admin notes
  and the Candidate_Timeline.
- The Candidate self-view with its own separate response shape and an
  allow-listed Candidate_Timeline.
- Server-side enforcement of the visibility rule and a testable guarantee that
  admin-internal content never reaches a Candidate response.
- Two-tier admin notes: create, read, edit and delete, with the tier recorded
  on each note.
- The architectural isolation of Human_Only_Notes from every AI input and
  retrieval path, and a dedicated internal contract that exposes only
  AI_Usable_Notes.
- Timeline entries for the events this feature adds.
- The File_View_Audit_Log: recording and reading.
- Candidate data deletion on request: request, HL fulfilment, erasure across
  `candidate-service`, object storage and `ai-matching-service`, and the
  data retained afterwards.
- Frontend screens for the admin file view, notes, audit log, candidate
  self-view and deletion request, in EN/AR/HE with RTL.

Out of scope (owned elsewhere or deferred):

- **Authentication, accounts, Roles, Sessions and account disposition**
  (disabling or deleting the identity Account) are owned by `auth-and-roles`
  (spec 1) and `identity-service`.
- **Candidate registration, the lifecycle state machine, the review queue and
  decline/approve actions** are owned by `candidate-registration-and-review`
  (spec 2). This spec does not change the lifecycle.
- **CV upload, parsing, confirmation and versioning** are owned by
  `cv-upload-and-parsing` (spec 4). This spec only reads their results.
- **The one-on-one record and write-up mechanics** are owned by
  `one-on-one-scheduling` (spec 5). This spec defines that the write-up is
  admin-internal and is withheld from Candidates when it exists; it does not
  create or edit it.
- **Applications, jobs, scores, guidance and threads** are owned by specs 7 to
  10. When those sections are added to the candidate file, each declares
  whether it is candidate-visible; until then it is absent from both views.
- **Using AI-usable notes in search or scoring** belongs to
  `matching-and-scoring` (spec 10). This spec only publishes the contract.
- **Email templates and delivery mechanics** are owned by `transactional-email`
  (spec 3).
- **Admin dashboard, pipeline views and CSV export** belong to
  `admin-dashboard-and-analytics` (spec 11).
- **AWS infrastructure**, including S3, SQS and Bedrock, is owned by
  `infra-baseline` (spec 12).
- Legal retention policy beyond the minimal retention stated in Requirement 14.

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Candidate_Service**: The `candidate-service` backend application; owner of
  the Candidate_File, Admin_Notes, the File_View_Audit_Log and the deletion
  workflow.
- **AI_Matching_Service**: The `ai-matching-service` backend application; owner
  of AI-derived artifacts such as the Raw_Extraction, the Structured_Extraction,
  and later embeddings and match results.
- **Identity_Service**: The `identity-service` backend application; source of
  truth for Accounts, Roles and Sessions.
- **Frontend**: The React single-page application that talks to the Platform
  through a single public API origin.
- **Role**: One of exactly three values: `HL_Admin`, `Candidate`, `Referrer`.
- **HL_Admin**: A Hasoub staff account with administrative privileges.
- **Candidate**: A community-member account seeking a tech job.
- **Referrer**: A senior-engineer account; has no access to any Candidate_File.
- **Account_Identifier**: The stable identifier issued by Identity_Service for
  an Account.
- **Session**: An authenticated context carrying the Account_Identifier and
  Role of the acting Account.
- **Candidate_Record**: The Candidate_Service record linked to a Candidate
  Account, holding the Candidate_Profile and Lifecycle_State (spec 2).
- **Candidate_Profile**: The profile fields of a Candidate_Record (spec 2).
- **Lifecycle_State**: The state of a Candidate_Record: `Registered`,
  `Under_Review`, `One_on_One_Scheduled`, `Approved_Active`, `Placed`,
  `Declined` (spec 2).
- **Decline_Message**: The Candidate-visible message stored when a
  Candidate_Record is declined (spec 2).
- **Candidate_Timeline**: The append-only record of events on a
  Candidate_Record, each entry carrying an event type, an actor identifier and
  a timestamp (spec 2).
- **CV_Version**, **Parse_Status**, **Original_File**, **Confirmed_CV_Facts**:
  As defined in `cv-upload-and-parsing`. The Current_Confirmed_CV_Facts are the
  Confirmed_CV_Facts that spec 4 treats as the Candidate_Record's current
  CV-derived facts.
- **Candidate_File**: The aggregate view of everything the Platform holds about
  one Candidate_Record, composed of File_Sections.
- **File_Section**: One named part of the Candidate_File (profile, lifecycle,
  CV information, decline message, Admin_Notes, Candidate_Timeline, and
  sections added by later specs).
- **Candidate_File_Admin**: The response shape of the Candidate_File returned to
  an HL_Admin.
- **Candidate_File_Self**: The response shape of the Candidate_File returned to
  the owning Candidate. It is a schema separate from Candidate_File_Admin.
- **Admin_Internal_Content**: Any content that a Candidate must never receive:
  Admin_Notes (both tiers), the one-on-one write-up, internal review rationale
  and any internal assessment.
- **Admin_Note**: A note authored by an HL_Admin on a Candidate_Record, with a
  Note_Tier, a body, an author identifier and timestamps.
- **Note_Tier**: Exactly one of `AI_Usable` or `Human_Only`.
- **AI_Usable_Note**: An Admin_Note with Note_Tier `AI_Usable`; private from the
  Candidate; later matching and search may use it.
- **Human_Only_Note**: An Admin_Note with Note_Tier `Human_Only`; private from
  the Candidate and excluded from every AI_Path.
- **AI_Path**: Any prompt, embedding, vector index, retrieval index, search
  index, matching input or other input to a model or to AI_Matching_Service,
  including any payload sent to or readable by AI_Matching_Service.
- **AI_Notes_Contract**: The internal Candidate_Service contract through which
  an authenticated internal service reads AI_Usable_Notes.
- **File_View_Audit_Log**: The append-only record of HL_Admin views of
  Candidate_Files, each entry carrying the viewing HL_Admin identifier, the
  Candidate_Record identifier, the view type and a timestamp.
- **View_Type**: One of `file`, `timeline`, `notes`, `cv`, `cv_original_file`.
- **Deletion_Request**: A Candidate's request that the Platform erase the
  Candidate's data, with a Deletion_Status.
- **Deletion_Status**: One of `Requested`, `Erasing`, `Completed`,
  `Completed_Pending_Downstream`, `Cancelled`.
- **Erasure**: The removal or irreversible anonymization of the data listed in
  Requirement 13 for one Candidate_Record.
- **Erasure_Tombstone**: The minimal record retained after Erasure, listed in
  Requirement 14.
- **Notification**: A message the Platform issues to a user; delivery mechanics
  are owned by `transactional-email` (spec 3).

## Requirements

### Requirement 1: Complete candidate file for HL admins

**User Story:** As an HL Admin, I want to open one complete file for a candidate, so that I can see everything about their journey in one place.

#### Acceptance Criteria

1. WHEN a request for the Candidate_File of an existing Candidate_Record is received through a Session whose Role is `HL_Admin`, THE Candidate_Service SHALL return a Candidate_File_Admin containing the Candidate_Profile, the Lifecycle_State, the CV information defined in Requirement 2, the Decline_Message (WHERE one is stored), the Admin_Notes defined in Requirement 5 and the Candidate_Timeline.
2. THE Candidate_Service SHALL return the Candidate_File_Admin regardless of which Account_Identifier the Candidate_Record is linked to.
3. IF a request for a Candidate_File names a Candidate_Record that does not exist, THEN THE Candidate_Service SHALL reject the request with a not-found result.
4. IF a request for a Candidate_File is received through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject the request on the admin endpoint with a forbidden result and SHALL NOT return any File_Section.
5. IF a request for a Candidate_File presents no authenticated Session, THEN THE Candidate_Service SHALL reject the request with an unauthenticated result and SHALL NOT return any File_Section.
6. IF a request for a Candidate_File names a Candidate_Record that has been erased under Requirement 13, THEN THE Candidate_Service SHALL reject the request with a not-found result.
7. WHEN the Candidate_File is returned, THE Candidate_Service SHALL return the Candidate_Timeline in chronological order, ascending by timestamp with a stable tie-break by append order.
8. THE Candidate_Service SHALL return the Candidate_File_Admin in a single response whose File_Sections reflect one consistent read of the Candidate_Record.

### Requirement 2: Confirmed CV information in the candidate file

**User Story:** As an HL Admin, I want the candidate file to show the candidate's confirmed CV information and original CVs, so that I can review their background without leaving the file.

#### Acceptance Criteria

1. THE Candidate_Service SHALL include in the Candidate_File_Admin the list of CV_Versions of the Candidate_Record, each with its upload metadata, Parse_Status and a flag identifying the current CV_Version.
2. WHERE the Candidate_Record has Current_Confirmed_CV_Facts, THE Candidate_Service SHALL include those Confirmed_CV_Facts in the Candidate_File_Admin, identified by the CV_Version they were confirmed for.
3. WHERE a CV_Version has Parse_Status `Confirmed`, THE Candidate_Service SHALL include that CV_Version's Confirmed_CV_Facts in the Candidate_File_Admin.
4. WHILE no CV_Version of the Candidate_Record has Parse_Status `Confirmed`, THE Candidate_Service SHALL return the CV information with an empty Confirmed_CV_Facts section and SHALL NOT substitute any Raw_Extraction or Structured_Extraction.
5. THE Candidate_Service SHALL obtain CV information for the Candidate_File from its own CV data and SHALL NOT call AI_Matching_Service to build the Candidate_File.
6. WHEN an HL_Admin requests access to an Original_File through the Candidate_File, THE Candidate_Service SHALL grant time-limited access through the Object_Storage_Interface using the access mechanism defined by `cv-upload-and-parsing` Requirement 10.
7. IF the Original_File of a listed CV_Version cannot be retrieved from object storage, THEN THE Candidate_Service SHALL still return the remaining File_Sections and SHALL mark that CV_Version's file as unavailable.
8. THE Candidate_Service SHALL NOT expose any internal object-storage address or internal AI_Matching_Service address in the Candidate_File_Admin.

### Requirement 3: Candidate self-view

**User Story:** As a Candidate, I want to see my own file, so that I know what HasoubLabs holds about me and where I stand.

#### Acceptance Criteria

1. WHEN a request for the Candidate_File is received through a Session whose Role is `Candidate` and whose Account_Identifier is linked to the target Candidate_Record, THE Candidate_Service SHALL return a Candidate_File_Self containing the Candidate_Profile, the Lifecycle_State, the Decline_Message WHERE one is stored, the Candidate's own CV_Versions with their Parse_Status, the Candidate's own Confirmed_CV_Facts and the Candidate-visible Candidate_Timeline entries defined in Requirement 4.
2. THE Candidate_Service SHALL derive the target of a Candidate self-view solely from the Session's Account_Identifier and SHALL NOT accept a Candidate_Record identifier from a Candidate for the self-view.
3. IF a Session whose Role is `Candidate` has no Candidate_Record, THEN THE Candidate_Service SHALL reject the self-view request with a not-found result.
4. IF a self-view request is received through a Session whose Role is not `Candidate`, THEN THE Candidate_Service SHALL reject the request on the self-view endpoint with a forbidden result.
5. IF a Session whose Role is `Candidate` requests any Candidate_File endpoint addressed by Candidate_Record identifier, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT return any File_Section, even if the identifier belongs to the Session's own Candidate_Record.
6. IF a self-view request presents no authenticated Session, THEN THE Candidate_Service SHALL reject the request with an unauthenticated result.
7. WHILE the Lifecycle_State of the Candidate_Record is `Declined`, THE Candidate_Service SHALL include the Decline_Message in the Candidate_File_Self.
8. WHILE a Deletion_Request of the Candidate_Record has Deletion_Status `Requested`, `Erasing` or `Completed_Pending_Downstream`, THE Candidate_Service SHALL include that Deletion_Status in the Candidate_File_Self.

### Requirement 4: Server-side visibility rule

**User Story:** As HasoubLabs, I want admin-internal content to be unreachable by candidates, so that candidates never see notes, the one-on-one write-up or internal assessment.

#### Acceptance Criteria

1. THE Candidate_Service SHALL define Candidate_File_Self and Candidate_File_Admin as separate response schemas, such that no Admin_Internal_Content field exists in the Candidate_File_Self schema.
2. THE Candidate_Service SHALL exclude every Admin_Note, of either Note_Tier, from every response returned to a Session whose Role is `Candidate`.
3. THE Candidate_Service SHALL exclude the one-on-one write-up and every internal assessment from every response returned to a Session whose Role is `Candidate`.
4. THE Candidate_Service SHALL return to a Candidate only Candidate_Timeline entries whose event type is on a Candidate-visible allow-list, and SHALL represent them in a schema separate from the admin Candidate_Timeline schema.
5. THE Candidate_Service SHALL place each event type introduced by this feature that concerns Admin_Notes, File_View_Audit_Log entries or Deletion_Request administration outside the Candidate-visible allow-list, with the exception of the Deletion_Request events defined in Requirement 12 that concern the Candidate's own request.
6. WHEN a new event type is added to the Candidate_Timeline without being placed on the Candidate-visible allow-list, THE Candidate_Service SHALL withhold entries of that event type from Candidate responses.
7. THE Candidate_Service SHALL NOT include any Admin_Note body, Note_Tier, note author identifier or note count in any error message, validation message or response header returned to a Candidate.
8. FOR ALL Admin_Notes with arbitrary body text, no response returned to a Session whose Role is `Candidate`, by any Candidate_Service endpoint, SHALL contain that body text (invariant property).
9. IF a Candidate requests an Admin_Note by identifier, THEN THE Candidate_Service SHALL reject the request with a forbidden result that does not reveal whether the Admin_Note exists.
10. THE Candidate_Service SHALL enforce every rule in this requirement server-side, independently of any Frontend behavior.

### Requirement 5: Two-tier admin notes

**User Story:** As an HL Admin, I want to write notes on a candidate and choose whether AI may use them, so that I can capture sensitive impressions without exposing them to search or models.

#### Acceptance Criteria

1. WHEN an HL_Admin submits a new Admin_Note with a Note_Tier of `AI_Usable` or `Human_Only` and a body that, after trimming leading and trailing whitespace, is at least 1 and at most 5000 characters, for an existing Candidate_Record, THE Candidate_Service SHALL persist the Admin_Note with its Note_Tier, body, author identifier and creation timestamp.
2. IF a new Admin_Note is submitted without a Note_Tier, THEN THE Candidate_Service SHALL reject the submission with a validation error identifying the tier field and SHALL NOT persist an Admin_Note.
3. IF a new Admin_Note is submitted with a Note_Tier other than `AI_Usable` or `Human_Only`, THEN THE Candidate_Service SHALL reject the submission with a validation error identifying the tier field and SHALL NOT persist an Admin_Note.
4. IF a new Admin_Note is submitted with a body that, after trimming, has length 0 or exceeds 5000 characters, THEN THE Candidate_Service SHALL reject the submission with a validation error identifying the body field and SHALL NOT persist an Admin_Note.
5. IF a new Admin_Note names a Candidate_Record that does not exist, THEN THE Candidate_Service SHALL reject the submission with a not-found result.
6. WHEN an HL_Admin requests the Admin_Notes of a Candidate_Record, THE Candidate_Service SHALL return all Admin_Notes of both Note_Tiers, each with its Note_Tier, author identifier and timestamps, ordered by creation timestamp ascending with a stable tie-break by creation order.
7. THE Candidate_Service SHALL store each Admin_Note with exactly one Note_Tier and SHALL treat the Note_Tier as immutable after creation.
8. IF an edit request attempts to change the Note_Tier of an existing Admin_Note, THEN THE Candidate_Service SHALL reject the request with a validation error and SHALL leave the Admin_Note unchanged.
9. WHEN the author of an Admin_Note submits a valid replacement body for that Admin_Note, THE Candidate_Service SHALL replace the body and record an updated timestamp.
10. IF an HL_Admin who is not the author of an Admin_Note submits an edit or delete for that Admin_Note, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL leave the Admin_Note unchanged.
11. WHEN the author of an Admin_Note deletes that Admin_Note, THE Candidate_Service SHALL remove the Admin_Note body from every Candidate_Service store, including any copy readable through the AI_Notes_Contract.
12. IF an Admin_Note request is received through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT read or change any Admin_Note.
13. IF an Admin_Note request presents no authenticated Session, THEN THE Candidate_Service SHALL reject the request with an unauthenticated result.
14. THE Candidate_Service SHALL apply the Role check as a router-level dependency and SHALL additionally confirm the `HL_Admin` Role in the service layer before executing any Admin_Note operation.

### Requirement 6: Human-only notes never enter an AI path

**User Story:** As HasoubLabs, I want human-only notes excluded from every AI input by design, so that sensitive notes can never influence a model, a search or a match.

#### Acceptance Criteria

1. THE Candidate_Service SHALL NOT include the body of any Human_Only_Note in any payload sent to AI_Matching_Service or to any model client.
2. THE Candidate_Service SHALL NOT include the body of any Human_Only_Note in any response of an endpoint that an internal service, including AI_Matching_Service, is authorized to call.
3. THE Candidate_Service SHALL keep Human_Only_Notes separable from AI_Usable_Notes at the storage and query level, such that no query used to serve the AI_Notes_Contract can return a Human_Only_Note.
4. THE Candidate_Service SHALL NOT write the body of any Human_Only_Note to a log record, a metric, a Candidate_Timeline entry, a File_View_Audit_Log entry, a Notification or an error report.
5. THE Candidate_Service SHALL NOT provide any search, filter or sort over Admin_Note bodies that is backed by an AI_Path.
6. IF an internal caller requests a Human_Only_Note through the AI_Notes_Contract by identifier, THEN THE Candidate_Service SHALL respond as if no such note exists.
7. WHEN an Admin_Note with Note_Tier `Human_Only` is created, edited or deleted, THE Candidate_Service SHALL NOT make any call to AI_Matching_Service.
8. FOR ALL Human_Only_Notes with arbitrary body text, no request captured on any Candidate_Service outbound client, and no response of any Candidate_Service endpoint reachable by an internal service, SHALL contain that body text (invariant property).
9. THE Candidate_Service SHALL provide an automated test that enumerates every Candidate_Service outbound client call and every internal-service endpoint and asserts Criteria 1 and 2 against a Human_Only_Note with a unique marker body.

### Requirement 7: AI-usable notes contract

**User Story:** As an engineer, I want a dedicated internal contract for AI-usable notes, so that later matching and search can use them without any path to human-only notes.

#### Acceptance Criteria

1. THE Candidate_Service SHALL publish the AI_Notes_Contract, which returns AI_Usable_Notes for a given Candidate_Record, each with its note identifier, body and timestamps.
2. THE Candidate_Service SHALL return from the AI_Notes_Contract only Admin_Notes whose Note_Tier is `AI_Usable`.
3. THE Candidate_Service SHALL return AI_Notes_Contract responses in a schema separate from the Candidate_File_Admin schema.
4. THE Candidate_Service SHALL restrict the AI_Notes_Contract to authenticated internal callers and SHALL reject a call from any user Session, of any Role, with a forbidden result.
5. IF an AI_Notes_Contract call presents no valid internal caller credential, THEN THE Candidate_Service SHALL reject the call with an unauthenticated result.
6. THE Candidate_Service SHALL NOT include in the AI_Notes_Contract any author identifier, Candidate_Profile contact field or Note_Tier value other than what Criterion 1 lists.
7. WHEN an AI_Usable_Note is deleted, THE Candidate_Service SHALL cease to return it from the AI_Notes_Contract.
8. WHEN a Candidate_Record has been erased under Requirement 13, THE Candidate_Service SHALL return an empty set from the AI_Notes_Contract for it.
9. THE Candidate_Service SHALL NOT call AI_Matching_Service to deliver AI_Usable_Notes and SHALL expose them on request only.

### Requirement 8: Timeline entries for file and note events

**User Story:** As an HL Admin, I want file and note activity on the timeline, so that I can see who changed what and when without exposing note content.

#### Acceptance Criteria

1. WHEN an Admin_Note is created, edited or deleted, THE Candidate_Service SHALL atomically persist the change together with exactly one Candidate_Timeline entry carrying an event type for the action, the Note_Tier, the note identifier, the acting HL_Admin identifier and the timestamp, such that either both are persisted or neither is.
2. THE Candidate_Service SHALL NOT include any Admin_Note body in any Candidate_Timeline entry.
3. WHEN a Deletion_Request changes Deletion_Status, THE Candidate_Service SHALL append exactly one Candidate_Timeline entry carrying the new Deletion_Status, the acting actor identifier and the timestamp.
4. THE Candidate_Service SHALL treat Candidate_Timeline entries added by this feature as append-only under `candidate-registration-and-review` Requirement 8.
5. IF the Candidate_Timeline entry cannot be persisted for a note or deletion action, THEN THE Candidate_Service SHALL reject the action and SHALL leave the Admin_Note or Deletion_Request unchanged.
6. THE Candidate_Service SHALL NOT record a Candidate_Timeline entry for a file view; file views are recorded only in the File_View_Audit_Log.

### Requirement 9: File view audit log recording

**User Story:** As HasoubLabs, I want a record of which admin viewed which candidate file, so that access to candidate data is accountable.

#### Acceptance Criteria

1. WHEN an HL_Admin is returned a Candidate_File_Admin, THE Candidate_Service SHALL append one File_View_Audit_Log entry with View_Type `file`, the HL_Admin identifier, the Candidate_Record identifier and the timestamp.
2. WHEN an HL_Admin is returned the Candidate_Timeline, the Admin_Notes, or the CV information of a Candidate_Record through an endpoint other than the Candidate_File_Admin, THE Candidate_Service SHALL append one File_View_Audit_Log entry with View_Type `timeline`, `notes` or `cv` respectively.
3. WHEN an HL_Admin is granted access to an Original_File, THE Candidate_Service SHALL append one File_View_Audit_Log entry with View_Type `cv_original_file` that includes the CV_Version identifier.
4. THE Candidate_Service SHALL NOT append a File_View_Audit_Log entry for a request that is rejected before any Candidate_Record data is returned.
5. THE Candidate_Service SHALL NOT append a File_View_Audit_Log entry for a Candidate viewing the Candidate's own file.
6. THE Candidate_Service SHALL NOT include any Candidate_Profile field value or Admin_Note body in a File_View_Audit_Log entry.
7. IF the File_View_Audit_Log entry cannot be persisted, THEN THE Candidate_Service SHALL withhold the requested Candidate_Record data and return an error result indicating a temporary failure.
8. THE Candidate_Service SHALL treat the File_View_Audit_Log as append-only, such that an existing entry cannot be modified or removed through any API.
9. IF a request attempts to modify or remove a File_View_Audit_Log entry, THEN THE Candidate_Service SHALL reject the request and SHALL leave every entry unchanged.
10. WHEN an HL_Admin views the same Candidate_File twice, THE Candidate_Service SHALL append two separate File_View_Audit_Log entries.
11. THE Candidate_Service SHALL record File_View_Audit_Log entries for HL_Admin views of the existing spec 2 and spec 4 admin endpoints that return Candidate_Record data, the Candidate_Timeline or CV data, in addition to the endpoints added by this feature.

### Requirement 10: File view audit log reading

**User Story:** As an HL Admin, I want to read the view audit log for a candidate file, so that I can check who has looked at it.

#### Acceptance Criteria

1. WHEN an HL_Admin requests the File_View_Audit_Log of a Candidate_Record, THE Candidate_Service SHALL return its entries in reverse chronological order, newest first, with a stable tie-break by append order.
2. THE Candidate_Service SHALL return the File_View_Audit_Log in pages of at most 100 entries and SHALL provide a way to retrieve every following page.
3. WHERE the Candidate_Record has no File_View_Audit_Log entries, THE Candidate_Service SHALL return an empty set.
4. WHEN an HL_Admin reads the File_View_Audit_Log, THE Candidate_Service SHALL NOT append a File_View_Audit_Log entry for that read.
5. IF a request for the File_View_Audit_Log is received through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT return any entry.
6. IF a request for the File_View_Audit_Log names a Candidate_Record that does not exist, THEN THE Candidate_Service SHALL reject the request with a not-found result.
7. THE Candidate_Service SHALL exclude the File_View_Audit_Log from every response returned to a Session whose Role is `Candidate`.
8. THE Candidate_Service SHALL return in each entry the viewing HL_Admin identifier, the View_Type and the timestamp.

### Requirement 11: Server-side authorization for the candidate file

**User Story:** As HasoubLabs, I want every candidate-file operation authorized on the server, so that the rules cannot be bypassed from the client.

#### Acceptance Criteria

1. THE Candidate_Service SHALL enforce each HL_Admin-only operation in this feature as a router-level Role check plus a service-layer rule that confirms the acting Role, such that the protected logic does not execute when only one of the two checks is satisfied.
2. THE Candidate_Service SHALL apply a service-layer row-level rule to every Candidate-facing operation that returns only data of the Candidate_Record linked to the Session's Account_Identifier.
3. IF a request is received through a Session whose Role is `Referrer`, THEN THE Candidate_Service SHALL reject it for every operation in this feature with a forbidden result.
4. IF a request is received through a Session whose Role is not one of `HL_Admin`, `Candidate` or `Referrer`, THEN THE Candidate_Service SHALL reject it with a forbidden result.
5. THE Candidate_Service SHALL resolve the acting Account_Identifier and Role through the Identity_Service contract used by `candidate-registration-and-review` Requirement 10.
6. IF the Identity_Service contract is unavailable, returns an error or times out, THEN THE Candidate_Service SHALL reject the dependent request with an error indicating the dependency is unavailable and SHALL NOT return any Candidate_Record data.
7. THE Candidate_Service SHALL enforce all rules in this requirement server-side, independently of any Frontend enforcement.

### Requirement 12: Candidate deletion request

**User Story:** As a Candidate, I want to ask HasoubLabs to delete my data, so that I stay in control of my personal information.

#### Acceptance Criteria

1. WHEN a Candidate submits a deletion request through a Session whose Account_Identifier is linked to a Candidate_Record that has no open Deletion_Request, THE Candidate_Service SHALL create a Deletion_Request with Deletion_Status `Requested` and the request timestamp.
2. IF a Candidate submits a deletion request while the Candidate_Record has a Deletion_Request in Deletion_Status `Requested`, `Erasing` or `Completed_Pending_Downstream`, THEN THE Candidate_Service SHALL reject the request with a conflict result and SHALL NOT create a second Deletion_Request.
3. WHEN a Deletion_Request is created, THE Candidate_Service SHALL append a Candidate_Timeline entry carrying the event type for the request, the Candidate's identifier and the timestamp.
4. WHILE a Deletion_Request has Deletion_Status `Requested`, THE Candidate_Service SHALL allow the owning Candidate to cancel it, setting Deletion_Status to `Cancelled`.
5. IF a cancel request targets a Deletion_Request whose Deletion_Status is not `Requested`, THEN THE Candidate_Service SHALL reject the cancel with a conflict result indicating the current Deletion_Status.
6. IF a deletion request or cancel request is received through a Session whose Role is not `Candidate`, THEN THE Candidate_Service SHALL reject it with a forbidden result.
7. IF a deletion request names a Candidate_Record other than the one linked to the Session's Account_Identifier, THEN THE Candidate_Service SHALL reject it with a forbidden result.
8. WHEN an HL_Admin requests the list of Deletion_Requests, THE Candidate_Service SHALL return the Deletion_Requests with their Deletion_Status, Candidate_Record identifier and timestamps, filtered by Deletion_Status WHERE a filter is supplied.
9. IF a request for the list of Deletion_Requests is received through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject it with a forbidden result.
10. THE Candidate_Service SHALL accept a deletion request in every Lifecycle_State.
11. WHERE a Candidate_Record is in a Lifecycle_State of `Under_Review` or `One_on_One_Scheduled` at the time of a deletion request, THE Candidate_Service SHALL NOT change the Lifecycle_State when creating the Deletion_Request.

### Requirement 13: Erasure on fulfilment

**User Story:** As an HL Admin, I want to fulfil a candidate's deletion request completely, so that the candidate's data is removed from the Platform.

#### Acceptance Criteria

1. WHEN an HL_Admin fulfils a Deletion_Request whose Deletion_Status is `Requested`, THE Candidate_Service SHALL set Deletion_Status to `Erasing` and perform Erasure of the Candidate_Record.
2. IF an HL_Admin attempts to fulfil a Deletion_Request whose Deletion_Status is not `Requested`, THEN THE Candidate_Service SHALL reject the action with a conflict result indicating the current Deletion_Status.
3. IF a fulfil action is received through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject it with a forbidden result and SHALL NOT erase any data.
4. THE Candidate_Service SHALL include in Erasure the Candidate_Profile personal data, the Decline_Message, every CV_Version record and its upload metadata, every Original_File in object storage, every Confirmed_CV_Facts record, every Admin_Note of both Note_Tiers and the free-text and personal content of Candidate_Timeline entries.
5. WHEN Erasure completes within Candidate_Service and in object storage, THE Candidate_Service SHALL request Erasure of all AI-derived artifacts for the Candidate_Record from AI_Matching_Service through the published AI_Matching_Service contract via a typed client.
6. WHEN AI_Matching_Service confirms Erasure of all artifacts, THE Candidate_Service SHALL set Deletion_Status to `Completed`.
7. IF the AI_Matching_Service contract is unavailable, returns an error or times out, THEN THE Candidate_Service SHALL set Deletion_Status to `Completed_Pending_Downstream`, retain the identifier needed to retry, and SHALL NOT revert any completed local Erasure.
8. WHEN an HL_Admin retries a Deletion_Request in Deletion_Status `Completed_Pending_Downstream`, THE Candidate_Service SHALL repeat only the AI_Matching_Service Erasure request.
9. THE Candidate_Service SHALL make Erasure idempotent, such that repeating a fulfil or retry produces the same final state and no error for data already erased.
10. IF Erasure of the Original_Files in object storage fails, THEN THE Candidate_Service SHALL keep the references needed to retry, SHALL leave Deletion_Status as `Erasing`, and SHALL return an error result.
11. WHEN Deletion_Status becomes `Completed`, THE Candidate_Service SHALL ensure that no Candidate_Service endpoint, including the AI_Notes_Contract and the File_View_Audit_Log, returns any erased personal data or Admin_Note body for the Candidate_Record.
12. WHEN Deletion_Status changes, THE Candidate_Service SHALL append a Candidate_Timeline entry that contains no erased personal data.
13. WHEN Deletion_Status becomes `Completed`, THE Candidate_Service SHALL issue a Notification to the Candidate's contact email address, captured before Erasure, using the existing transactional-email notification mechanism, and SHALL NOT retain that email address after the Notification is issued or fails.
14. IF issuing the Notification fails, THEN THE Candidate_Service SHALL retain Deletion_Status `Completed`.
15. THE Candidate_Service SHALL perform the local part of Erasure for one Candidate_Record atomically, such that either all local data listed in Criterion 4 is erased or none is.
16. IF a request after Erasure presents the Account_Identifier of an erased Candidate_Record, THEN THE Candidate_Service SHALL NOT restore any erased data and SHALL treat the Account_Identifier as having no Candidate_Record, subject to Requirement 14 criterion 3.

### Requirement 14: Data retained after erasure

**User Story:** As HasoubLabs, I want a minimal, privacy-safe record kept after erasure, so that accountability and the cooling period still hold without keeping personal data.

#### Acceptance Criteria

1. WHEN Erasure completes, THE Candidate_Service SHALL retain an Erasure_Tombstone containing only the Candidate_Record identifier, the erasure completion timestamp, the identifier of the fulfilling HL_Admin and the Deletion_Request identifier.
2. WHERE the erased Candidate_Record had Lifecycle_State `Declined`, THE Candidate_Service SHALL additionally retain the Account_Identifier and the recorded decline time until the Cooling_Period has elapsed, and SHALL delete them once it has.
3. WHILE the Cooling_Period retained under Criterion 2 has not elapsed, THE Candidate_Service SHALL apply `candidate-registration-and-review` Requirement 7 to a registration by that Account_Identifier.
4. THE Candidate_Service SHALL retain File_View_Audit_Log entries for the erased Candidate_Record, each containing only the viewing HL_Admin identifier, the Candidate_Record identifier, the View_Type and the timestamp.
5. THE Candidate_Service SHALL NOT retain any Candidate_Profile field, CV content, Confirmed_CV_Facts, Admin_Note body or Decline_Message after Erasure completes.
6. THE Candidate_Service SHALL NOT expose the Erasure_Tombstone to a Session whose Role is `Candidate`.
7. WHEN an HL_Admin requests an erased Candidate_Record's Erasure_Tombstone and File_View_Audit_Log, THE Candidate_Service SHALL return them without any erased personal data.

### Requirement 15: Local-first operation and service boundaries

**User Story:** As an engineer, I want this feature to run locally within existing service boundaries, so that no new infrastructure or service is needed.

#### Acceptance Criteria

1. THE Platform SHALL implement the Candidate_File, Admin_Notes, File_View_Audit_Log and deletion workflow within Candidate_Service and SHALL NOT introduce a new microservice.
2. THE Candidate_Service SHALL NOT read or write the AI_Matching_Service database or schema, and SHALL NOT import AI_Matching_Service models, repositories or business logic.
3. THE Candidate_Service SHALL perform every call to AI_Matching_Service through a typed client in its `app/clients/` package consuming the AI_Matching_Service published contract.
4. THE Candidate_Service SHALL reuse the existing spec 2 and spec 4 contracts and models for the Candidate_Record, Candidate_Timeline, CV_Version and Confirmed_CV_Facts and SHALL NOT duplicate their data.
5. WHERE configuration selects the local implementations of the Object_Storage_Interface and the AI_Matching_Service contract, THE Platform SHALL run all behavior in this feature using local Docker Compose Postgres and local implementations, without any AWS account or resource.
6. THE Platform SHALL provision no AWS resource as part of this feature.
7. THE Candidate_Service SHALL document every new configuration setting, including the page size limit and the internal caller credential setting, in the Candidate_Service `.env.example`.
8. THE Candidate_Service SHALL NOT expose any internal service address in any response returned to the Frontend.
9. THE Candidate_Service SHALL record every schema change needed by this feature in Candidate_Service's own migration history only.

### Requirement 16: Frontend admin candidate file, notes and audit log

**User Story:** As an HL Admin, I want a candidate file screen with notes and an access log in my language, so that I can work a candidate end to end.

#### Acceptance Criteria

1. THE Frontend SHALL provide a candidate file page for HL_Admins that displays the Candidate_File_Admin sections defined in Requirement 1.
2. THE Frontend SHALL provide a notes panel in which an HL_Admin selects the Note_Tier before saving a note, with no default tier preselected.
3. THE Frontend SHALL label each displayed Admin_Note with its Note_Tier using localized text that states whether AI may use the note.
4. THE Frontend SHALL provide a view of the File_View_Audit_Log for the displayed Candidate_Record.
5. THE Frontend SHALL provide a view of the Deletion_Requests and a fulfil action for an HL_Admin.
6. WHEN the Platform rejects a note, fulfil or retry action, THE Frontend SHALL display a localized message identifying the reason.
7. THE Frontend SHALL render note bodies and Candidate_Profile text containing English, Arabic or Hebrew, including mixed-direction text, with correct text direction.
8. THE Frontend SHALL render every user-facing string in this feature through i18n keys with English, Arabic and Hebrew entries and SHALL NOT hard-code any display string.
9. THE Frontend SHALL render the candidate file page, notes panel, audit log view and deletion views correctly in right-to-left layout for Arabic and Hebrew.
10. THE Frontend SHALL restrict these pages to HL_Admins in the UI and SHALL rely on the Platform's server-side authorization for enforcement.

### Requirement 17: Frontend candidate self-view and deletion request

**User Story:** As a Candidate, I want to see my own file and ask for my data to be deleted in my language, so that I understand and control my information.

#### Acceptance Criteria

1. THE Frontend SHALL provide a candidate self-view page that displays the Candidate_File_Self sections defined in Requirement 3.
2. THE Frontend SHALL display no note, notes panel, audit log or administrative control to a Candidate.
3. THE Frontend SHALL provide a deletion request action that requires an explicit confirmation step stating, in localized text, that the request asks HasoubLabs to erase the Candidate's data.
4. WHILE a Deletion_Request has Deletion_Status `Requested`, THE Frontend SHALL display the status and a cancel action.
5. WHEN the Platform rejects a deletion request or cancel, THE Frontend SHALL display a localized message identifying the reason.
6. THE Frontend SHALL render every user-facing string in this feature through i18n keys with English, Arabic and Hebrew entries and SHALL NOT hard-code any display string.
7. THE Frontend SHALL render the self-view and deletion views correctly in right-to-left layout for Arabic and Hebrew.
8. THE Frontend SHALL rely on the Platform's server-side authorization and SHALL NOT be the sole enforcement of the visibility rule.

## Assumptions and Open Questions

These shape the requirements above. They need confirmation before design.

1. **Deletion is fulfilled by an HL_Admin, not instantly by the Candidate.**
   The PRD says "deletion on candidate request". Requirement 12 and 13 model a
   request, then admin fulfilment. If HL wants automatic erasure after a grace
   period, Requirements 12 and 13 change.
2. **Cooling-period retention after erasure (Requirement 14.2).** Without it a
   declined Candidate could erase and re-register immediately. The retained
   data is the Account_Identifier and decline time only. Confirm this is
   acceptable.
3. **Identity Account disposition.** This spec erases `candidate-service` and
   `ai-matching-service` data only. Whether the identity Account is disabled or
   deleted is left to `identity-service` and not specified here.
4. **Note edit and delete rights.** Only the author may edit or delete a note
   (Requirement 5.9 and 5.10). Confirm that two admins sharing a file should
   not edit each other's notes.
5. **Note edit history.** Edits replace the body and keep no previous version.
   Say so if HL wants history.
6. **Admin visibility of unconfirmed CV parse.** The admin file shows only
   Confirmed_CV_Facts (Requirement 2.4), consistent with the confirm gate. Say
   so if admins should see an unconfirmed parse.
7. **Placed candidates and legal retention.** No retention override is
   defined for Placed candidates or for legal holds.
8. **Downstream data not yet built.** Applications, threads and embeddings do
   not exist yet. Each later spec must add its data to Erasure (Requirement 13)
   and declare its File_Section visibility (Requirement 4).

## Out of Scope

- Authentication, accounts, Roles, Sessions and identity Account disposition
  (spec 1, `identity-service`).
- Candidate registration, the lifecycle state machine, the review queue,
  approve and decline (spec 2).
- CV upload, parsing, confirmation and versioning (spec 4).
- Creation and editing of the one-on-one record and write-up (spec 5).
- Applications, jobs, scoring, CV guidance and threads (specs 7 to 10).
- Use of AI-usable notes in search, scoring or any model prompt (spec 10).
- Email templates and delivery mechanics (spec 3).
- Admin dashboard, pipeline views, analytics and CSV export (spec 11).
- AWS infrastructure and cloud implementations of any interface (spec 12).
