# Requirements Document

**Status:** approved (2026-10-18)

## Introduction

This feature establishes candidate onboarding and the HasoubLabs (HL) review
process for Hasoub Talent Bridge. After a Candidate authentication account
exists (created by `auth-and-roles`, spec 1), the Candidate completes a
registration profile, enters an HL-driven review lifecycle, and is either
approved into the active pipeline or declined with a message. It gives HL
admins one controlled place to see candidates awaiting review and to drive each
candidate from registration toward placement.

The owning backend service is `candidate-service`, which is the source of truth
for the confirmed candidate profile, the candidate lifecycle state machine, the
candidate review process, and the candidate timeline. This feature INTRODUCES
the append-only candidate timeline that every later candidate-facing spec adds
to. `identity-service` remains the source of truth for accounts,
authentication, roles and sessions; `candidate-service` links a candidate
record to an identity account by the account identifier and never owns or
duplicates authentication or account identity.

The candidate lifecycle is Registered → Under Review → One-on-one Scheduled →
Approved/Active → Placed, with Declined reachable from Under Review and from
One-on-one Scheduled. This spec fully specifies the transitions it drives
(registration into Registered, moving into review, admin approve, admin
decline) and models — but does not fully specify — transitions whose triggering
mechanics belong to later specs (one-on-one scheduling in spec 5, Placed on
hire in spec 8). A declined Candidate may re-register only after a configurable
cooling period (default six months). No acceptance or decline is ever
automatic: approve and decline are explicit HL_Admin actions, and every state
transition and review action is recorded in the timeline with the acting actor
and a timestamp.

Authorization is enforced server-side in every case: admin-only review actions
are enforced as a router-level Role dependency plus a service-layer row-level
rule, and a Candidate may read and edit only the candidate record linked to the
Candidate's own account. Privacy invariants are preserved: a Candidate never
receives admin-internal review content (internal review rationale, admin notes,
one-on-one write-up); the Candidate-visible decline message is distinct from any
internal rationale.

### Scope boundaries

In scope:

- Candidate registration/profile onboarding for an existing Candidate account:
  a registration profile form capturing required and optional business-level
  profile fields owned by `candidate-service`.
- The candidate lifecycle state machine owned by `candidate-service`, its
  states, and the transitions this feature drives (registration, moving into
  review, admin approve, admin decline), including which later-owned states the
  machine must support.
- The append-only candidate timeline introduced by this feature: one entry per
  candidate state transition and per review action, each carrying the acting
  actor and a timestamp.
- The HL_Admin review queue: listing candidates awaiting review and acting on
  them.
- Admin decline with a Candidate-visible decline message, distinct from any
  internal rationale.
- Cooling period and re-registration eligibility for a declined Candidate
  (default six months, configurable).
- Server-side authorization: admin-only review actions and the candidate's
  own-record-only access rule.
- Observable, configurable cross-service interaction with `identity-service`
  (confirming the acting account's identity and Role, and that a registering
  account is a Candidate) expressed as behavior, not as concrete endpoints.

Out of scope (explicitly deferred or owned elsewhere):

- **Authentication, accounts and roles** are owned by `auth-and-roles`
  (spec 1). Account creation, login, sessions, email verification, password
  reset, role assignment and the seed admin are out of scope here. This feature
  treats the `identity-service` account/Role/session model as an established
  upstream contract.
- **CV upload, parsing and validation** are owned by `cv-upload-and-parsing`
  (spec 4). No CV file handling, text extraction, parsing or confirmation is
  specified here.
- **One-on-one scheduling mechanics** (slot proposal, counter-proposal, `.ics`
  emails, reminders, reschedule/cancel, outcome write-up) are owned by
  `one-on-one-scheduling` (spec 5). This spec only models the One-on-one
  Scheduled state as one the lifecycle must support.
- **The full candidate file and two-tier admin notes** detail is owned by
  `candidate-file-and-admin-notes` (spec 6). This spec specifies only the
  registration profile and the review lifecycle, not the complete file view,
  note tiers, or view audit log.
- **Transactional email delivery mechanics** are owned by `transactional-email`
  (spec 3). This spec specifies only that a decline issues a notification
  carrying the decline message, not how the message is delivered.
- **Applications and the external application flow** are owned by
  `applications-external-flow` (spec 8), including the Placed-on-hire trigger.
- **Referrer registration and verification** are owned by `referrers-and-jobs`
  (spec 7). Referrers are not Candidates and take no part in this feature.
- **AWS infrastructure** is deferred to `infra-baseline` (spec 12). This spec
  provisions no AWS resource and expresses only observable, configurable
  behavior so local development needs no AWS account.

## Glossary

- **Platform**: The Hasoub Talent Bridge system as a whole.
- **Candidate_Service**: The `candidate-service` backend application; the
  source of truth for the Candidate_Profile, the candidate lifecycle, the
  Candidate_Timeline and the candidate review process.
- **Identity_Service**: The `identity-service` backend application; the
  established source of truth for accounts, authentication, Roles and sessions.
- **Frontend**: The React single-page application that talks to the Platform
  through a single public API origin.
- **Role**: One of exactly three values defined by Identity_Service:
  `HL_Admin`, `Candidate`, `Referrer`.
- **HL_Admin**: A Hasoub staff account with administrative privileges.
- **Candidate**: A community-member account seeking a tech job.
- **Referrer**: A senior-engineer account; not a Candidate and not a participant
  in this feature.
- **Account**: An Identity_Service user record, identified by an
  Account_Identifier, owning identity, credentials, Role and account state.
- **Account_Identifier**: The stable identifier issued by Identity_Service for
  an Account, used by Candidate_Service to link a Candidate_Record to an Account.
- **Session**: An authenticated context established by Identity_Service, carrying
  the Account_Identifier and the Role of the acting Account.
- **Candidate_Record**: The Candidate_Service record linked one-to-one to a
  Candidate Account by Account_Identifier, holding the Candidate_Profile, the
  Lifecycle_State and the Candidate_Timeline reference.
- **Candidate_Profile**: The onboarding profile owned by Candidate_Service,
  composed of required and optional profile fields.
- **Lifecycle_State**: The current state of a Candidate_Record in the candidate
  lifecycle: one of `Registered`, `Under_Review`, `One_on_One_Scheduled`,
  `Approved_Active`, `Placed`, `Declined`.
- **Review_Queue**: The set of Candidate_Records awaiting HL_Admin review,
  presented to HL_Admins.
- **Decline_Message**: The Candidate-visible message an HL_Admin provides when
  declining a Candidate_Record.
- **Internal_Review_Rationale**: Any admin-internal review content (internal
  rationale, admin notes, one-on-one write-up) that a Candidate never receives.
- **Cooling_Period**: The configurable minimum duration (default six months)
  that must elapse after a decline before the associated Account may re-register.
- **Candidate_Timeline**: The append-only record of Candidate_Record state
  transitions and review actions, each entry carrying the acting actor
  identifier and a timestamp.
- **Notification**: A message the Platform issues to a Candidate; its delivery
  mechanics are owned by `transactional-email` (spec 3).

## Requirements

### Requirement 1: Candidate registration profile onboarding

**User Story:** As a Candidate with an existing account, I want to complete my registration profile, so that HasoubLabs has the information needed to review me.

#### Acceptance Criteria

1. WHEN a registration-profile submission is received through a Session whose Role is `Candidate` and whose Account_Identifier has no existing Candidate_Record, and all required Candidate_Profile fields are present and valid, THE Candidate_Service SHALL create exactly one Candidate_Record linked to that Account_Identifier with Lifecycle_State `Registered`.
2. THE Candidate_Service SHALL require the following Candidate_Profile fields for a successful registration and validate each as specified: full name (non-empty after trimming, at most 200 characters); contact email (a syntactically valid email address of at most 254 characters); phone number (non-empty, in international format of 7 to 20 characters consisting of digits and an optional leading plus sign); country or location of residence (non-empty after trimming, at most 100 characters); and years of professional experience (an integer from 0 to 60 inclusive).
3. THE Candidate_Service SHALL accept the following Candidate_Profile fields as optional and, WHERE provided, validate each as specified: desired job title or role (at most 150 characters); key skills (at most 50 entries, each at most 60 characters); preferred languages (at most 20 entries, each at most 60 characters); LinkedIn or portfolio URL (a syntactically valid URL of at most 2048 characters); and a free-text summary (at most 2000 characters).
4. IF a registration-profile submission omits any required Candidate_Profile field or provides any required or optional field value that violates the bounds or format in criteria 2 and 3, THEN THE Candidate_Service SHALL reject the submission with a validation error identifying each offending field and SHALL NOT create a Candidate_Record.
5. IF a registration-profile submission is received for an Account_Identifier that already has a Candidate_Record, THEN THE Candidate_Service SHALL reject the submission with a conflict result and SHALL NOT create a second Candidate_Record for that Account_Identifier.
6. IF a registration-profile submission is received through a Session whose Role is not `Candidate`, THEN THE Candidate_Service SHALL reject the submission with a forbidden result and SHALL NOT create a Candidate_Record.
7. WHEN a Candidate_Record is created by registration, THE Candidate_Service SHALL atomically persist the Candidate_Record together with exactly one Candidate_Timeline entry capturing the creation and the transition to Lifecycle_State `Registered`, the acting actor identifier, and the timestamp, such that either both are persisted or neither is, WHERE the acting actor is the registering Candidate Account.

### Requirement 2: Candidate views and edits own profile

**User Story:** As a Candidate, I want to view and update my own profile, so that my information stays accurate before and during review.

#### Acceptance Criteria

1. WHEN a Candidate requests a Candidate_Record through a Session whose Account_Identifier is linked to that Candidate_Record, THE Candidate_Service SHALL return that Candidate_Record's Candidate_Profile and Lifecycle_State.
2. IF a Candidate requests a Candidate_Record whose linked Account_Identifier differs from the Session's Account_Identifier, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT return that Candidate_Record.
3. WHEN a Candidate submits an update to the Candidate_Profile of the Candidate_Record linked to the Session's Account_Identifier, WHILE that Candidate_Record's Lifecycle_State is `Registered`, `Under_Review`, or `One_on_One_Scheduled`, with all updated fields valid, THE Candidate_Service SHALL apply the update to that Candidate_Profile.
4. IF a Candidate submits a profile update that omits or invalidates any required Candidate_Profile field, THEN THE Candidate_Service SHALL reject the update with a validation error identifying each offending field and SHALL leave the Candidate_Profile unchanged.
5. IF a Candidate submits a profile update for a Candidate_Record whose Lifecycle_State is not `Registered`, `Under_Review`, or `One_on_One_Scheduled`, THEN THE Candidate_Service SHALL reject the update with a result indicating the Candidate_Profile is not editable in the current Lifecycle_State and SHALL leave the Candidate_Profile unchanged.
6. IF a Candidate submits a profile update targeting a Candidate_Record whose linked Account_Identifier differs from the Session's Account_Identifier, THEN THE Candidate_Service SHALL reject the update with a forbidden result and SHALL leave that Candidate_Record's Candidate_Profile unchanged.
7. THE Candidate_Service SHALL exclude every Internal_Review_Rationale from the Candidate_Record representation returned to a Candidate.

### Requirement 3: Candidate lifecycle state machine

**User Story:** As HasoubLabs, I want each candidate to follow one defined lifecycle, so that every candidate's status is explicit and consistent.

#### Acceptance Criteria

1. THE Candidate_Service SHALL represent each Candidate_Record's Lifecycle_State as exactly one of `Registered`, `Under_Review`, `One_on_One_Scheduled`, `Approved_Active`, `Placed`, `Declined`.
2. THE Candidate_Service SHALL permit a transition from `Registered` to `Under_Review`, from `Under_Review` to `One_on_One_Scheduled`, from `One_on_One_Scheduled` to `Approved_Active`, from `Approved_Active` to `Placed`, from `Under_Review` to `Declined`, and from `One_on_One_Scheduled` to `Declined`.
3. IF a transition is requested whose originating and resulting Lifecycle_State pair is not among the permitted transitions in criterion 2, THEN THE Candidate_Service SHALL reject the transition with an error result indicating the transition is not permitted, SHALL leave the Lifecycle_State unchanged, and SHALL NOT append a Candidate_Timeline entry for the rejected transition.
4. WHEN any Lifecycle_State transition is applied, THE Candidate_Service SHALL record an entry in the Candidate_Timeline capturing the originating Lifecycle_State, the resulting Lifecycle_State, the acting actor identifier, and the timestamp.
5. THE Candidate_Service SHALL NOT apply any Lifecycle_State transition to `Approved_Active` or to `Declined` without an explicit HL_Admin action, so that no approval or decline occurs automatically.
6. THE Candidate_Service SHALL treat `Placed` and `Declined` as terminal Lifecycle_States that have no permitted outgoing transition, such that any transition requested from `Placed` or from `Declined` is rejected under criterion 3.
7. IF two or more Lifecycle_State transitions are requested concurrently for the same Candidate_Record, THEN THE Candidate_Service SHALL apply at most one of those transitions and SHALL reject every other concurrent transition request under criterion 3, such that the Candidate_Record retains exactly one Lifecycle_State.

### Requirement 4: HL Admin review queue

**User Story:** As an HL Admin, I want to see the candidates awaiting review, so that I can work through them and act on each one.

#### Acceptance Criteria

1. WHEN an HL_Admin requests the Review_Queue through a Session whose Role is `HL_Admin`, THE Candidate_Service SHALL return the set of Candidate_Records whose Lifecycle_State is `Under_Review`, ordered deterministically and identically across repeated requests with the same data by the time each Candidate_Record entered `Under_Review`, and SHALL return an empty set WHEN no Candidate_Record has Lifecycle_State `Under_Review`.
2. IF a request for the Review_Queue is made through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT return any Candidate_Record.
3. WHEN an HL_Admin moves a Candidate_Record whose Lifecycle_State is `Registered` into review, THE Candidate_Service SHALL set that Candidate_Record's Lifecycle_State to `Under_Review` and SHALL record the transition in the Candidate_Timeline with the acting HL_Admin identifier and the timestamp.
4. IF an HL_Admin requests to move a Candidate_Record whose Lifecycle_State is not `Registered` into review, THEN THE Candidate_Service SHALL reject the request with a result indicating the current Lifecycle_State does not permit the transition and SHALL leave the Lifecycle_State unchanged.
5. WHEN an HL_Admin requests an existing Candidate_Record through a Session whose Role is `HL_Admin`, THE Candidate_Service SHALL return that Candidate_Record regardless of which Account_Identifier it is linked to.
6. IF an HL_Admin requests a Candidate_Record that does not exist through a Session whose Role is `HL_Admin`, THEN THE Candidate_Service SHALL reject the request with a not-found result and SHALL NOT return any Candidate_Record.

### Requirement 5: Admin approve

**User Story:** As an HL Admin, I want to approve a candidate, so that the candidate enters the active pipeline.

#### Acceptance Criteria

1. WHEN an HL_Admin submits an approve action for an existing Candidate_Record whose Lifecycle_State is `One_on_One_Scheduled`, through a Session whose Role is `HL_Admin`, THE Candidate_Service SHALL set that Candidate_Record's Lifecycle_State to `Approved_Active`.
2. IF an approve action is submitted through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject the action with a forbidden result and SHALL leave the Lifecycle_State unchanged.
3. IF an approve action targets a Candidate_Record whose Lifecycle_State is not one from which the transition to `Approved_Active` is permitted, THEN THE Candidate_Service SHALL reject the action with a conflict result indicating the current Lifecycle_State and SHALL leave the Lifecycle_State unchanged.
4. IF an approve action targets an Account_Identifier or Candidate_Record identifier for which no Candidate_Record exists, THEN THE Candidate_Service SHALL reject the action with a not-found result and SHALL NOT create or alter any Candidate_Record.
5. WHEN a Candidate_Record transitions to `Approved_Active`, THE Candidate_Service SHALL append exactly one entry to the Candidate_Timeline capturing the originating Lifecycle_State, the resulting Lifecycle_State `Approved_Active`, the acting HL_Admin identifier, and the timestamp.

### Requirement 6: Admin decline with message

**User Story:** As an HL Admin, I want to decline a candidate with a message, so that the candidate is told the outcome while internal reasoning stays private.

#### Acceptance Criteria

1. WHEN an HL_Admin submits a decline action carrying a Decline_Message that, after trimming leading and trailing whitespace, is at least 1 and at most 2000 characters for a Candidate_Record whose Lifecycle_State is `Under_Review` or `One_on_One_Scheduled`, through a Session whose Role is `HL_Admin`, THE Candidate_Service SHALL set that Candidate_Record's Lifecycle_State to `Declined` and SHALL store the Decline_Message.
2. IF a decline action is submitted through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject the action with a forbidden result and SHALL leave the Lifecycle_State unchanged.
3. IF a decline action targets a Candidate_Record whose Lifecycle_State is not `Under_Review` or `One_on_One_Scheduled`, THEN THE Candidate_Service SHALL reject the action and SHALL leave the Lifecycle_State unchanged.
4. IF a decline action is submitted with a Decline_Message that, after trimming leading and trailing whitespace, has length 0 or exceeds 2000 characters, THEN THE Candidate_Service SHALL reject the action with a validation error identifying the message field and SHALL leave the Lifecycle_State unchanged.
5. WHEN a Candidate_Record transitions to `Declined`, THE Candidate_Service SHALL record an entry in the Candidate_Timeline capturing the transition, the acting HL_Admin identifier, and the timestamp, and SHALL record the time of decline for Cooling_Period evaluation.
6. WHEN a Candidate_Record transitions to `Declined`, THE Candidate_Service SHALL issue a Notification to the declined Candidate carrying the Decline_Message, and IF issuing that Notification fails, THEN THE Candidate_Service SHALL retain the `Declined` Lifecycle_State, the stored Decline_Message, and the recorded Candidate_Timeline entry.
7. THE Candidate_Service SHALL make the Decline_Message available to the declined Candidate and SHALL exclude every Internal_Review_Rationale from the declined Candidate's view of the Candidate_Record.

### Requirement 7: Cooling period and re-registration

**User Story:** As HasoubLabs, I want a declined candidate to wait before re-registering, so that re-applications are spaced by a defined cooling period.

#### Acceptance Criteria

1. THE Candidate_Service SHALL resolve the Cooling_Period from configuration as a non-negative duration, defaulting to six months WHERE no configuration value is supplied.
2. IF the configured Cooling_Period value is absent, non-numeric, or a negative duration, THEN THE Candidate_Service SHALL apply the default Cooling_Period of six months.
3. IF a registration-profile submission is received for an Account_Identifier whose most recent Candidate_Record has Lifecycle_State `Declined` and the elapsed time from that Candidate_Record's recorded decline time to the submission time is less than the Cooling_Period, THEN THE Candidate_Service SHALL reject the submission with a result indicating the earliest permitted re-registration time, computed as the recorded decline time plus the Cooling_Period, and SHALL NOT create a new Candidate_Record.
4. WHEN a registration-profile submission is received for an Account_Identifier whose most recent Candidate_Record has Lifecycle_State `Declined` and the elapsed time from that Candidate_Record's recorded decline time to the submission time is greater than or equal to the Cooling_Period, THE Candidate_Service SHALL create a new current Candidate_Record linked to that Account_Identifier with Lifecycle_State `Registered`, such that the new Candidate_Record supersedes the prior `Declined` Candidate_Record as the Account_Identifier's current Candidate_Record.
5. WHEN a new Candidate_Record is created through re-registration after a Cooling_Period, THE Candidate_Service SHALL record an entry in the Candidate_Timeline capturing the re-registration, the resulting Lifecycle_State `Registered`, the acting actor identifier, and the timestamp.

### Requirement 8: Append-only candidate timeline

**User Story:** As an HL Admin, I want a complete history of each candidate's status changes and review actions, so that I can see who did what and when.

#### Acceptance Criteria

1. WHEN any Candidate_Record Lifecycle_State transition or review action occurs, THE Candidate_Service SHALL append exactly one Candidate_Timeline entry carrying an event-type classification of that event, the acting actor identifier, and the timestamp.
2. THE Candidate_Service SHALL treat the Candidate_Timeline as append-only, such that an existing entry cannot be modified or removed.
3. IF a request attempts to modify or remove an existing Candidate_Timeline entry, THEN THE Candidate_Service SHALL reject the request and SHALL leave every Candidate_Timeline entry unchanged.
4. WHEN an HL_Admin requests the Candidate_Timeline for a Candidate_Record through a Session whose Role is `HL_Admin`, THE Candidate_Service SHALL return all Candidate_Timeline entries for that Candidate_Record in chronological order, ascending by timestamp with a stable tie-break by append order.
5. IF a request for a Candidate_Timeline is made through a Session whose Role is not `HL_Admin` and whose Account_Identifier is not linked to the target Candidate_Record, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT return any Candidate_Timeline entry.
6. WHERE a Candidate_Timeline entry references Internal_Review_Rationale, THE Candidate_Service SHALL exclude that entry's Internal_Review_Rationale content from any Candidate_Timeline representation returned to a Candidate.

### Requirement 9: Server-side authorization and record ownership

**User Story:** As HasoubLabs, I want review actions and record access enforced on the server, so that access rules cannot be bypassed from the client.

#### Acceptance Criteria

1. THE Candidate_Service SHALL enforce every HL_Admin-only review action as a router-level Role check and SHALL additionally apply a service-layer rule that confirms the acting Role is `HL_Admin` before executing the action.
2. IF a request to an HL_Admin-only review action is received through a Session whose Role is not `HL_Admin`, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT execute the protected review logic, independently of any router-level check.
3. WHERE an endpoint returns Candidate_Records, WHILE the Session Role is `HL_Admin`, THE Candidate_Service SHALL return Candidate_Records regardless of the owning Account_Identifier.
4. WHERE an endpoint returns Candidate_Records, WHILE the Session Role is `Candidate`, THE Candidate_Service SHALL apply a service-layer row-level rule that returns only the Candidate_Record linked to the Session's Account_Identifier and excludes every Candidate_Record linked to any other Account_Identifier, independently of any router-level check.
5. IF a Session whose Role is `Candidate` requests a specific Candidate_Record that is not linked to that Session's Account_Identifier, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT return that Candidate_Record.
6. IF a request to a review action or a Candidate_Record presents no authenticated Session, THEN THE Candidate_Service SHALL reject the request with an unauthenticated result and SHALL NOT execute the protected logic.
7. IF a request is received through a Session whose Role is not one of the three values `HL_Admin`, `Candidate`, or `Referrer`, THEN THE Candidate_Service SHALL reject the request with a forbidden result and SHALL NOT execute the protected logic.
8. THE Candidate_Service SHALL enforce all authorization rules in this requirement server-side, independently of any Frontend enforcement.

### Requirement 10: Cross-service identity integration

**User Story:** As an engineer, I want candidate-service to rely on identity-service for accounts and roles, so that identity stays single-sourced and services stay decoupled.

#### Acceptance Criteria

1. THE Candidate_Service SHALL treat Identity_Service as the source of truth for Accounts, Roles and Sessions, and SHALL link each Candidate_Record to an Account solely by Account_Identifier.
2. THE Candidate_Service SHALL NOT store or duplicate Account credentials, authentication state, or the Role definition owned by Identity_Service.
3. THE Candidate_Service SHALL NOT read or write Identity_Service's database or schema directly, and SHALL obtain any required Account or Role information through Identity_Service's published contract via a typed client.
4. WHEN Candidate_Service needs to confirm that a registering Account is a `Candidate` or to resolve an acting actor's Role, THE Candidate_Service SHALL request that information through the configured Identity_Service contract via the typed client and SHALL use the returned Account_Identifier and Role in the dependent request.
5. IF the Identity_Service contract does not return a response within a configured request timeout not exceeding 10 seconds when Candidate_Service requires Account or Role confirmation, THEN THE Candidate_Service SHALL treat the dependency as unavailable.
6. IF the Identity_Service contract is unavailable, returns an error, or times out when Candidate_Service requires Account or Role confirmation, THEN THE Candidate_Service SHALL reject the dependent request with an error indicating the dependency is unavailable and SHALL leave every Candidate_Record unchanged.
7. IF the Identity_Service contract confirms that the registering Account's Role is not `Candidate`, THEN THE Candidate_Service SHALL reject the dependent request with an error indicating the Account is not a Candidate and SHALL leave every Candidate_Record unchanged.
8. THE Candidate_Service SHALL obtain the address of the Identity_Service contract from configuration and SHALL NOT include or expose any internal Identity_Service address in any response returned to the Frontend.

## Out of Scope

- Authentication, account creation, login, sessions, email verification,
  password reset, Role assignment and the seed admin (owned by `auth-and-roles`,
  spec 1).
- CV upload, parsing, text extraction and confirmation (owned by
  `cv-upload-and-parsing`, spec 4).
- One-on-one scheduling mechanics: slot proposal, counter-proposal, `.ics`
  emails, reminders, reschedule/cancel and the outcome write-up (owned by
  `one-on-one-scheduling`, spec 5).
- The full candidate file view, two-tier admin notes, and view audit log
  (owned by `candidate-file-and-admin-notes`, spec 6).
- Transactional email templates, batching and delivery mechanics (owned by
  `transactional-email`, spec 3).
- Applications and the external application flow, including the Placed-on-hire
  trigger (owned by `applications-external-flow`, spec 8).
- Referrer registration and verification (owned by `referrers-and-jobs`,
  spec 7).
- AWS infrastructure and any cloud implementation of an interface (owned by
  `infra-baseline`, spec 12).
